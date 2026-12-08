"""동 점수 공식 검증: 지금 방식(중앙값 → 순위) vs 상철 제안(평균 → 업종 평균 쪽으로 당기기 → 배수·등급).

질문: 동 점수가 그 동 가게들의 '실제' 1년 폐업을 얼마나 잘 맞히나. 당기는 세기 k는 몇이 좋은가.

- 모델: T_bc3h_seoul (관측 2020~2022 학습, model/t_bc3h_seoul/xgb_s*.json). 평가 연도를 학습에 쓰지 않은 모델이어야 한다
- 동 점수: 그 해 스냅샷의 같은 업종 가게 자리 전부(건물 확인)를 '새로 여는 개인 가게'로 예측
  (영업연수 0, 면적 업종 중앙값, 브랜드 미입력 — 서비스 점수표와 같은 가정). 자리 5곳 미만 동 제외
- 실제: 같은 스냅샷의 인허가 연결·건물 확인 점포(모델 평가 대상)의 다음 해 폐업 여부
- 정의 (팀 시안 문구 기준, 2026-11-26)
    동 평균 = 동 자리 예측 폐업률 평균, 업종 평균 = 같은 도시·업종 자리 전체 평균
    당긴 값 = (자리 수 × 동 평균 + k × 업종 평균) ÷ (자리 수 + k), 배수 = 당긴 값 ÷ 업종 평균
    등급 = 배수 < 0.8 매우 낮음, < 0.95 낮음, < 1.05 보통, < 1.2 높음, 그 이상 매우 높음
- 평가: 실제 점포에 그 동의 값을 붙여 폐업을 맞히는 AUC (도시별, 업종 안 비교라 배수·순위점수 모두 업종 간 비교 가능)
- k 고르기는 val(관측 2023 → 2024)로만 한다. test(2024 → 2025)는 --test 로 마지막에 한 번만

실행: .venv/bin/python -u scripts/validate_dong_score.py [--test]
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from model.predict import AGE, AREA, BRAND_MATCH, RANK_SRC, SHARE, _interp  # noqa: E402

VERSIONS = ROOT / "data" / "processed" / "versions"
MODEL = ROOT / "model" / "t_bc3h_seoul"
CITY_FILES = {"부산": (VERSIONS / "T_bc3h", ""), "서울": (VERSIONS / "T_bc3h_seoul", "seoul_")}
SPLIT = "test" if "--test" in sys.argv else "val"
KS = [0, 5, 10, 20, 50, 100]
MIN_SITES = 5
GRADES = [(0.8, "매우 낮음"), (0.95, "낮음"), (1.05, "보통"), (1.2, "높음"), (np.inf, "매우 높음")]
KEY = ["구", "행정동명", "업종"]

spec = json.loads((MODEL / "busan" / "features.json").read_text(encoding="utf-8"))
FEATURES, CATS, PCT = spec["features"], spec["categories"], spec["percentile_features"]
BOOSTERS = [xgb.Booster(model_file=str(MODEL / f.removeprefix("../"))) for f in spec["model_files"]]


def pct_table(s):
    s = s.dropna()
    t = pd.DataFrame({"v": s, "p": s.rank(pct=True)}).groupby("v")["p"].max().sort_index()
    return {"values": t.index.to_numpy(float), "pct": t.to_numpy(float)}


def site_closure(raw):
    """그 해 스냅샷 자리 전부를 '새로 여는 개인 가게'로 예측한 폐업 확률 (건물 확인 자리만)"""
    s = raw.copy()
    for c in PCT:
        s[c] = s[c].rank(pct=True)  # 그 해 스냅샷 안 백분위 (학습과 같은 기준)
    matched = raw[raw["인허가_매칭"] == 1]
    area_med = matched.groupby("업종")[AREA].median()
    s[AGE] = 0
    s[AREA] = s["업종"].map(area_med).astype(float)
    s[SHARE] = s["반경300m_동종업종수"] / s["반경300m_전체점포수"].replace(0, np.nan)
    for d, src in RANK_SRC.items():  # 기본값(영업연수 0·면적 중앙값)을 그 해 같은 업종 실제 분포 안 순위로
        ref = {ind: pct_table(g[src]) for ind, g in raw.groupby("업종")}
        vals = s[src] if src not in (AGE, AREA) else s[src]
        s[d] = [float(np.interp(v, ref[i]["values"], ref[i]["pct"])) if pd.notna(v) and len(ref[i]["values"]) else np.nan
                for v, i in zip(vals, s["업종"])]
    s[BRAND_MATCH] = 0
    s[[f for f in spec["brand_features"] if f != BRAND_MATCH]] = np.nan
    s["면적_대_업종중앙값"] = s[AREA] / raw.groupby("업종")[AREA].transform("median")
    s["점포면적_건물비중"] = s[AREA] / np.expm1(s["건물_연면적_log"]).replace(0, np.nan)
    s["프랜차이즈여부"] = 0
    s = s[s["건물_상태"] == "정상"]
    X = s[FEATURES].copy()
    for c in spec["categorical"]:
        X[c] = pd.Categorical(X[c].astype(str), categories=CATS[c])
    dm = xgb.DMatrix(X, enable_categorical=True)
    s["p"] = np.mean([b.predict(dm) for b in BOOSTERS], axis=0)  # 모델 출력 = 폐업 확률
    return s


def dong_table(sites, k):
    g = sites.groupby(KEY)["p"].agg(mean="mean", median="median", n="size").reset_index()
    ind_mean = sites.groupby("업종")["p"].mean()
    g = g[g["n"] >= MIN_SITES].copy()
    g["ind_mean"] = g["업종"].map(ind_mean)
    g["shrunk"] = (g["n"] * g["mean"] + k * g["ind_mean"]) / (g["n"] + k)
    g["ratio"] = g["shrunk"] / g["ind_mean"]
    g["grade"] = pd.cut(g["ratio"], [-np.inf] + [b for b, _ in GRADES], labels=[n for _, n in GRADES], right=False)
    # 지금 방식: 생존 확률 중앙값의 업종 안 순위(높을수록 좋음). p가 폐업 확률이라 폐업 쪽 순위 = 폐업 확률 중앙값 순위
    g["rank_score"] = g.groupby("업종")["median"].rank(pct=True) * 100
    return g


def main():
    print(f"평가: {SPLIT} ({'관측 2023 → 2024' if SPLIT == 'val' else '관측 2024 → 2025'}), 모델 T_bc3h_seoul(2020~2022 학습)\n")
    out = {}
    for city, (folder, pre) in CITY_FILES.items():
        raw = pd.read_parquet(folder / f"{pre}{SPLIT}.parquet")
        for c in ["구", "업종"]:
            raw[c] = raw[c].astype(str)
        sites = site_closure(raw)
        actual = raw[(raw["인허가_매칭"] == 1) & (raw["건물_상태"] == "정상")][KEY + ["survived"]].copy()
        actual["closed"] = 1 - actual["survived"]
        res = {}
        for k in KS:
            t = dong_table(sites, k)
            a = actual.merge(t, on=KEY, how="inner")
            res[k] = {"auc_ratio": roc_auc_score(a["closed"], a["ratio"]), "n": len(a)}
            if k == 0:
                res["지금 방식"] = {"auc_ratio": roc_auc_score(a["closed"], a["rank_score"]), "n": len(a)}
        base = actual["closed"].mean()
        print(f"[{city}] 자리 {len(sites):,}곳, 점수 있는 동·업종 {len(t):,}, 실제 점포 {res[0]['n']:,} (폐업률 {base:.1%})")
        print(f"  지금 방식(중앙값 순위) AUC {res['지금 방식']['auc_ratio']:.4f}")
        for k in KS:
            print(f"  평균 + 당기기 k={k:<3} AUC {res[k]['auc_ratio']:.4f}")
        out[city] = (sites, actual, res)

    best = max(KS, key=lambda k: sum(out[c][2][k]["auc_ratio"] * out[c][2][k]["n"] for c in out))
    print(f"\n점포 수 가중 AUC가 가장 높은 k = {best} (상철 시안 20)")
    for k in sorted({best, 20}):
        print(f"\n등급별 실제 폐업률 (k={k}, 업종 평균 대비 배수는 실제 폐업률 ÷ 그 업종 실제 폐업률)")
        for city, (sites, actual, _) in out.items():
            t = dong_table(sites, k)
            a = actual.merge(t, on=KEY, how="inner")
            a["ind_actual"] = a.groupby("업종")["closed"].transform("mean")
            g = a.groupby("grade", observed=False).agg(동=("행정동명", lambda x: 0), 점포=("closed", "size"),
                                                         실제폐업률=("closed", "mean"), 실제배수=("ind_actual", "mean"))
            g["실제배수"] = g["실제폐업률"] / g["실제배수"]
            dong_n = t.groupby("grade", observed=False).size()
            print(f"  [{city}]")
            for grade, r in g.iterrows():
                print(f"    {grade:<5} 동·업종 {dong_n.get(grade, 0):>6,}  실제 점포 {int(r['점포']):>7,}  "
                      f"실제 폐업률 {r['실제폐업률']:.1%}  업종 대비 {r['실제배수']:.2f}배")


if __name__ == "__main__":
    main()
