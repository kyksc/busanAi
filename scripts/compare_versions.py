"""
피처 구성 4개 버전(data/processed/versions/*)으로 모델을 각각 학습하고, 같은 질문에 답이 달라지는지 비교한다.
xgboost가 필요하다 (requirements-model.txt). 실행: python compare_versions.py

학습: train_2020 + train_2021 + train (2020~2022 관측), 인허가_매칭 == 1 점포만 (서비스 기준), 얕은 XGBoost
      (depth 3, lr 0.05, 300개, 시드 3개 평균). features.json의 percentile_by_year 컬럼은 스플릿 안에서 백분위로 바꾼다.
      모델은 data/processed/versions/{버전}/models/xgb_s{시드}.json 으로 저장한다 (git 미추적).
검증: val(2023 관측 -> 2024) 인허가 매칭 점포의 AUC (버전별).
질문: "동 + 업종". 2024-12 기준 그 동에 있는 점포 자리들의 피처로 점수를 매겨 중앙값을 답으로 한다.
      서비스 입력처럼 보이도록 인허가_영업연수 = 0, 인허가_시설면적 = 업종 중앙값으로 맞춘다.
      점수 = 업종 안에서 동들의 생존 확률 중앙값을 백분위로 바꾼 값 (0~100, PRD 11.3 추천 방식).
출력: docs/data/version_comparison.md, data/processed/versions/comparison/*.csv
"""
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from scipy.stats import spearmanr
from sklearn.metrics import roc_auc_score

from build_labels import load_rows
from make_versions import DEFAULT_PARAMS, NOT_IN_ENSEMBLE, SIZE_VERSIONS, VERSIONS, VERSION_PARAMS, OUT_DIR
import json

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
# --all-years: 관측 2020~2024(라벨 2025까지) 5개 스플릿을 모두 학습에 쓰는 최종(서비스용) 모델.
# val·test가 학습에 들어가므로 이 모델의 AUC는 정직한 평가가 아니다 (참고용). 기존 모델은 덮어쓰지 않는다.
ALL_YEARS = "--all-years" in sys.argv
REUSE_MODELS = "--reuse-models" in sys.argv  # 저장된 모델을 다시 학습하지 않고 불러온다
TRAIN_SPLITS = ["train_2020", "train_2021", "train", "val", "test"] if ALL_YEARS else ["train_2020", "train_2021", "train"]
MODEL_DIRNAME = "models_all_years" if ALL_YEARS else "models"
OUT_SUFFIX = "_all_years" if ALL_YEARS else ""
SEEDS = (0, 1, 2)
MIN_SITES = 5
QUESTIONS = [
    ("전포동", "카페"), ("우동", "카페"), ("광안동", "카페"), ("대연동", "카페"), ("남포동", "카페"),
    ("연산동", "치킨"), ("우동", "치킨"), ("부전동", "치킨"),
    ("하단동", "편의점"), ("장전동", "편의점"), ("부전동", "미용실"), ("광안동", "미용실"),
]


def load_split(version, split, spec):
    d = pd.read_parquet(OUT_DIR / version / f"{split}.parquet")
    for c in spec["percentile_by_year"]:
        d[c] = d[c].rank(pct=True)
    return d


def prepare(version):
    spec = json.loads((OUT_DIR / version / "features.json").read_text(encoding="utf-8"))
    feats = spec["features"]
    train = pd.concat([load_split(version, s, spec) for s in TRAIN_SPLITS], ignore_index=True)
    train = train[train["인허가_매칭"] == 1].reset_index(drop=True)
    val = load_split(version, "val", spec)
    val = val[val["인허가_매칭"] == 1].reset_index(drop=True)
    test = load_split(version, "test", spec)
    for c in spec["categorical"]:
        cats = sorted(set(train[c].dropna().astype(str)) | set(val[c].dropna().astype(str)) | set(test[c].dropna().astype(str)))
        for d in (train, val, test):
            d[c] = pd.Categorical(d[c].astype(str).where(d[c].notna()), categories=cats)
    return spec, feats, train, val, test


def fit(version, feats, train):
    models = []
    for s in SEEDS:
        params = {**DEFAULT_PARAMS, **VERSION_PARAMS.get(version, {})}
        m = xgb.XGBClassifier(tree_method="hist", enable_categorical=True, random_state=s, **params)
        m.fit(train[feats], 1 - train["survived"])
        models.append(m)
        mdir = OUT_DIR / version / MODEL_DIRNAME
        mdir.mkdir(exist_ok=True)
        m.save_model(mdir / f"xgb_s{s}.json")
    return models


def predict(models, df, feats):
    return np.mean([m.predict_proba(df[feats])[:, 1] for m in models], axis=0)


def load_saved(version):
    out = []
    for s in SEEDS:
        m = xgb.XGBClassifier(enable_categorical=True, tree_method="hist")
        m.load_model(OUT_DIR / version / MODEL_DIRNAME / f"xgb_s{s}.json")
        out.append(m)
    return out


ENSEMBLE = "M_ensemble"


def main():
    legal = {r["상가업소번호"]: (r["시군구명"], r["법정동명"]) for r in load_rows("202412")}
    results, areas = {}, {}
    for version in VERSIONS:
        spec, feats, train, val, test = prepare(version)
        saved = (OUT_DIR / version / MODEL_DIRNAME / "xgb_s0.json").exists()
        models = load_saved(version) if (REUSE_MODELS and saved) else fit(version, feats, train)
        val_pred = predict(models, val, feats)
        auc = roc_auc_score(1 - val["survived"], val_pred)

        site = test.copy()
        site["인허가_영업연수"] = 0.0
        if "인허가_시설면적" in train:  # 피처 수별 버전 일부는 중복 제거로 면적이 빠져 있다
            med = train.groupby("업종", observed=True)["인허가_시설면적"].median()
            site["인허가_시설면적"] = site["업종"].astype(str).map(med.to_dict())
        site["p_close"] = predict(models, site, feats)
        site["survival"] = 1 - site["p_close"]
        site["구_법정동"] = site["상가업소번호"].map(legal)
        results[version] = {"auc": auc, "site": site, "val_pred": val_pred, "val_y": 1 - val["survived"].values}
        print(f"{version}: 피처 {len(feats)}개, 학습 {len(train):,}행, val(매칭) AUC {auc:.3f}")

    # 앙상블: 버전별 폐업 확률의 평균. 점포 자리 행 순서가 버전마다 같으므로 그대로 평균한다.
    members = [v for v in results if v not in SIZE_VERSIONS and v not in NOT_IN_ENSEMBLE]  # 앙상블은 기존 11개 버전만 (피처 수별 버전 제외)
    ens_site = results[members[0]]["site"].copy()
    ens_site["p_close"] = np.mean([results[v]["site"]["p_close"].values for v in members], axis=0)
    ens_site["survival"] = 1 - ens_site["p_close"]
    ens_auc = roc_auc_score(results[members[0]]["val_y"], np.mean([results[v]["val_pred"] for v in members], axis=0))
    results[ENSEMBLE] = {"auc": ens_auc, "site": ens_site}
    print(f"{ENSEMBLE}: {len(members)}개 버전 평균, val(매칭) AUC {ens_auc:.3f}")
    ens_dir = OUT_DIR / ENSEMBLE
    ens_dir.mkdir(exist_ok=True)
    (ens_dir / f"ensemble{OUT_SUFFIX}.json").write_text(json.dumps(
        {"method": "버전별 폐업 확률(시드 3개 평균)의 단순 평균", "members": members, "models_dir": MODEL_DIRNAME,
         "val_auc_service_basis": round(ens_auc, 4)}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 모든 (행정동, 업종) 지역의 점수
    score_tables = {}
    for version, r in results.items():
        s = r["site"]
        g = s.groupby(["구", "행정동명", "업종"], observed=True)["survival"].agg(["median", "size"]).reset_index()
        g = g[g["size"] >= MIN_SITES].copy()
        g["score"] = g.groupby("업종", observed=True)["median"].rank(pct=True) * 100
        score_tables[version] = g.set_index(["구", "행정동명", "업종"])
    keys = score_tables["A_base"].index
    for t in score_tables.values():
        keys = keys.intersection(t.index)

    train_text = ("학습 2020~2024 관측(라벨 2025까지) 전체, **val·test 포함이라 AUC는 참고용(학습 데이터 점수)**"
                  if ALL_YEARS else "학습 2020~2022")
    lines = ["# 피처 구성 버전 비교 (같은 질문, 다른 모델)" + (" - 전체 연도 학습" if ALL_YEARS else ""), "",
             f"`scripts/compare_versions.py{' --all-years' if ALL_YEARS else ''}`로 생성. {train_text}, 인허가 매칭 점포, 얕은 XGBoost(시드 3개). "
             "점수 = 업종 안에서 동 생존 확률 중앙값의 백분위(0~100). 2024-12 기준 그 동의 점포 자리들로 계산했고 "
             "영업연수는 0, 시설면적은 업종 중앙값으로 맞췄다.", "",
             "## 1. 모델 성능 (val 2023 -> 2024, 인허가 매칭 점포" + (", 학습에 포함된 데이터라 부풀려짐)" if ALL_YEARS else ")"), "",
             "| 버전 | 피처 수 | AUC |", "|---|---:|---:|"]
    for v, r in results.items():
        n_feat = len(VERSIONS[v]) if v in VERSIONS else f"{len(VERSIONS)}개 모델 평균"
        lines.append(f"| {v} | {n_feat} | {r['auc']:.3f} |")

    lines += ["", "## 2. 질문별 답 (점수 0~100 / 생존 확률 %)", "",
              "| 질문 | 점포 자리 수 | " + " | ".join(results) + " | 점수 최대 차이 |", "|---|---:|" + "---:|" * (len(results) + 1)]
    q_rows = []
    for dong, industry in QUESTIONS:
        cells, scores, n = [], [], None
        for version, r in results.items():
            s = r["site"]
            area = s[(s["업종"].astype(str) == industry) & s["구_법정동"].map(lambda x: x is not None and x[1] == dong)]
            if len(area) < MIN_SITES:
                cells.append("자리 부족"); continue
            n = len(area)
            gu_dongs = area.groupby(["구", "행정동명"], observed=True).size().index
            tbl = score_tables[version]
            sc = np.mean([tbl.loc[(g, d, industry), "score"] for g, d in gu_dongs if (g, d, industry) in tbl.index])
            surv = area["survival"].median() * 100
            scores.append(sc)
            cells.append(f"{sc:.0f} / {surv:.1f}")
            q_rows.append({"질문": f"{dong} {industry}", "버전": version, "점수": sc, "생존확률": surv})
        spread = f"{max(scores) - min(scores):.0f}" if len(scores) > 1 else "-"
        lines.append(f"| {dong} {industry} | {n} | " + " | ".join(cells) + f" | {spread} |")

    lines += ["", "## 3. 버전 간 순위 일치도 (모든 행정동 x 업종, 점수 기준)", "",
              "| 비교 | Spearman | 업종별 상위 20% 겹침 |", "|---|---:|---:|"]
    names = list(results)
    base = names[0]
    for other in names[1:]:
        a, b = score_tables[base].loc[keys, "score"], score_tables[other].loc[keys, "score"]
        rho = spearmanr(a, b).correlation
        overlap = []
        for ind in a.index.get_level_values("업종").unique():
            ia, ib = a.xs(ind, level="업종"), b.xs(ind, level="업종")
            k = max(1, int(len(ia) * 0.2))
            overlap.append(len(set(ia.nlargest(k).index) & set(ib.nlargest(k).index)) / k)
        lines.append(f"| {base} vs {other} | {rho:.3f} | {np.mean(overlap):.0%} |")
    lines += ["", "## 4. 가장 크게 달라지는 지역 (A_base 대비 F_compact 점수 차이 상위 10)", "",
              "| 지역 | A_base | F_compact | 차이 |", "|---|---:|---:|---:|"]
    diff = (score_tables["F_compact"].loc[keys, "score"] - score_tables["A_base"].loc[keys, "score"])
    for (gu, dong, ind), dv in diff.reindex(diff.abs().sort_values(ascending=False).index).head(10).items():
        lines.append(f"| {gu} {dong} {ind} | {score_tables['A_base'].loc[(gu, dong, ind), 'score']:.0f} | "
                     f"{score_tables['F_compact'].loc[(gu, dong, ind), 'score']:.0f} | {dv:+.0f} |")

    out = ROOT / "docs" / "data" / f"version_comparison{OUT_SUFFIX}.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cmp_dir = OUT_DIR / f"comparison{OUT_SUFFIX}"
    cmp_dir.mkdir(exist_ok=True)
    pd.DataFrame(q_rows).to_csv(cmp_dir / "question_answers.csv", index=False, encoding="utf-8-sig")
    for v, t in score_tables.items():
        t.reset_index().to_csv(cmp_dir / f"area_scores_{v}.csv", index=False, encoding="utf-8-sig")
    print(f"-> {out}")


if __name__ == "__main__":
    main()
