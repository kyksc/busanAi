"""
발표용 데모 질문 6개를 피처 구성 버전(make_versions.py의 VERSIONS: A_base, B_prev_all, E_all, F_compact,
G_hourly, H_hourly_rent)으로 각각 답해 비교한다.
compare_versions.py가 학습·저장한 모델(data/processed/versions/*/models)을 쓴다. xgboost 필요.

질문
  1 부산에 창업할 업종 추천            4업종의 평균 생존 확률 순위
  2 남구 + 예산 3천만원 업종 추천       남구 4업종 순위까지만. 예산은 업종별 창업비용 데이터가 없어 반영하지 못한다
  3 남구 카페 지역 Top5 (점수별)       남구 행정동의 카페 점수 상위 5
  4 전포동 vs 서면 카페 비교           서면은 법정동 부전동(부산진구)으로 본다
  5 전포동 카페 점수와 이유            SHAP(내장 TreeSHAP) 기여도 상위 요인
  6 전포동 상권 데이터 조회            유동(이동), 업종 분포, 경쟁 강도 (모델과 무관한 조회)
--all-years를 주면 compare_versions.py --all-years가 학습한 전체 연도 모델(2020~2024 관측)로 답한다.

점수 = 업종 안에서 행정동들의 생존 확률 중앙값을 백분위로 바꾼 값 (0~100). 계산 방식은 compare_versions.py와 같다.
출력: docs/data/demo_questions.md
"""
import json
import warnings
from collections import Counter

import numpy as np
import pandas as pd
import xgboost as xgb

from build_labels import load_rows
from compare_versions import (ALL_YEARS, ENSEMBLE, MIN_SITES, MODEL_DIRNAME, OUT_DIR, OUT_SUFFIX, SEEDS, prepare,
                              predict)
from make_versions import NOT_IN_ENSEMBLE, SIZE_VERSIONS, VERSIONS

warnings.filterwarnings("ignore")
ROOT = OUT_DIR.parent.parent.parent
INDUSTRIES = ["카페", "편의점", "미용실", "치킨"]


def budget_section(budget_thousand_won, year=2024):
    """업종별로 창업 금액 합계가 예산 이하인 프랜차이즈 브랜드 비율과 대표 브랜드(가맹점 수 상위)."""
    from brand_features import INDUSTRY_MAP
    raw = ROOT / "data" / "raw"
    cost = pd.read_csv(raw / f"ftc_brand_startup_{year}.csv", dtype=str, encoding="utf-8-sig")
    stats = pd.read_csv(raw / f"ftc_brand_stats_{year}.csv", dtype=str, encoding="utf-8-sig")
    cost["smtnAmt"] = pd.to_numeric(cost["smtnAmt"], errors="coerce")
    stats["frcsCnt"] = pd.to_numeric(stats["frcsCnt"], errors="coerce").fillna(0)
    # 두 파일의 법인명 표기가 달라 브랜드명으로만 합친다 (같은 브랜드명이 여럿이면 가맹점 수가 큰 쪽)
    d = cost.merge(stats.groupby("brandNm", as_index=False)["frcsCnt"].max(), on="brandNm", how="left")
    d = d[d["smtnAmt"] > 0]
    out = ["", f"**예산 {budget_thousand_won // 10000:,}천만 원({budget_thousand_won:,}천원) 이하 프랜차이즈 브랜드** (공정위 {year})", "",
           "| 업종 | 브랜드 수 | 예산 이하 비율 | 창업 금액 중앙값 | 예산 이하 대표 브랜드 (가맹점 수 상위) |", "|---|---:|---:|---:|---|"]
    for industry in INDUSTRIES:
        sub = d[d["indutyMlsfcNm"].isin(INDUSTRY_MAP[industry])]
        ok = sub[sub["smtnAmt"] <= budget_thousand_won]
        top = ok.sort_values("frcsCnt", ascending=False).head(3)["brandNm"].str.replace(r"\(.*?\)", "", regex=True).tolist()
        out.append(f"| {industry} | {len(sub):,} | {len(ok) / max(len(sub), 1):.0%} | {sub['smtnAmt'].median() / 10:,.0f}만원 | "
                   + ", ".join(top) + " |")
    return out


def load_models(version):
    out = []
    for s in SEEDS:
        m = xgb.XGBClassifier(enable_categorical=True, tree_method="hist")
        m.load_model(OUT_DIR / version / MODEL_DIRNAME / f"xgb_s{s}.json")
        out.append(m)
    return out


def build_site(version, legal):
    spec, feats, train, val, test = prepare(version)
    models = load_models(version)
    site = test.copy()
    site["인허가_영업연수"] = 0.0
    if "인허가_시설면적" in train:  # 피처 수별 버전 일부는 중복 제거로 면적이 빠져 있다
        med = train.groupby("업종", observed=True)["인허가_시설면적"].median()
        site["인허가_시설면적"] = site["업종"].astype(str).map(med.to_dict())
    site["survival"] = 1 - predict(models, site, feats)
    site["legal"] = site["상가업소번호"].map(legal)
    site["industry"] = site["업종"].astype(str)
    return spec, feats, models, site


def area_scores(site):
    g = site.groupby(["구", "행정동명", "industry"], observed=True)["survival"].agg(["median", "size"]).reset_index()
    g = g[g["size"] >= MIN_SITES].copy()
    g["score"] = g.groupby("industry")["median"].rank(pct=True) * 100
    return g


def score_of(site, table, industry, mask):
    area = site[mask & (site.industry == industry)]
    if len(area) < MIN_SITES:
        return None, len(area)
    pairs = area.groupby(["구", "행정동명"], observed=True).size().index
    t = table[table.industry == industry].set_index(["구", "행정동명"])
    vals = [t.loc[p, "score"] for p in pairs if p in t.index]
    return (float(np.mean(vals)) if vals else None), len(area)


def contributions(models, feats, df):
    X = df[feats]
    contrib = []
    for m in models:
        dm = xgb.DMatrix(X, enable_categorical=True)
        contrib.append(m.get_booster().predict(dm, pred_contribs=True)[:, :-1])
    return pd.DataFrame(np.mean(contrib, axis=0), columns=feats, index=df.index)


def describe(df, col):
    s = df[col]
    if str(s.dtype) == "category" or s.dtype == object:
        return str(s.astype(str).mode().iloc[0])
    v = s.median()
    return "결측" if pd.isna(v) else (f"{v:,.0f}" if abs(v) >= 100 else f"{v:.3g}")


def main():
    legal = {r["상가업소번호"]: r["법정동명"] for r in load_rows("202412")}
    runs = {}
    for version in VERSIONS:
        spec, feats, models, site = build_site(version, legal)
        runs[version] = {"feats": feats, "models": models, "site": site, "table": area_scores(site)}
        print(f"{version}: 점포 자리 {len(site):,}개")

    # 앙상블: 버전별 폐업 확률의 평균 (점포 자리 행 순서가 같다). 이유(SHAP)는 멤버 기여도의 평균.
    members = [v for v in VERSIONS if v not in SIZE_VERSIONS and v not in NOT_IN_ENSEMBLE]  # 앙상블은 기존 11개 버전만
    ens_site = runs[members[0]]["site"].copy()
    ens_site["survival"] = np.mean([runs[v]["site"]["survival"].values for v in members], axis=0)
    # 값 표시용 컬럼은 모든 버전의 피처를 모아서 채운다 (버전마다 쓰는 피처가 다르다)
    all_feats = []
    for m in members:
        for col in runs[m]["feats"]:
            if col not in ens_site.columns:
                ens_site[col] = runs[m]["site"][col]
            if col not in all_feats:
                all_feats.append(col)
    runs[ENSEMBLE] = {"feats": all_feats, "models": None, "site": ens_site,
                      "table": area_scores(ens_site), "members": members}
    versions = list(runs)
    model_text = ("전체 연도 학습(2020~2024 관측, 라벨 2025까지, 서비스용)" if ALL_YEARS else "2020~2022 학습")
    L = [f"# 발표 데모 질문 6개 x 버전 {len(VERSIONS)}개" + (" - 전체 연도 학습" if ALL_YEARS else ""), "",
         f"`scripts/demo_questions.py{' --all-years' if ALL_YEARS else ''}`로 생성. 모델은 `compare_versions.py`가 학습한 것({model_text}, 인허가 매칭 점포, 시드 3개). "
         "점수 = 업종 안에서 행정동 생존 확률 중앙값의 백분위(0~100, 높을수록 생존에 유리). "
         "2024-12 기준 그 지역에 있는 점포 자리들로 계산했고 영업연수 0, 시설면적은 업종 중앙값으로 맞췄다.", ""]

    # 1
    L += ["## 1. 부산에 창업할 업종 추천", "", "평균 생존 확률(%) 순위. 업종 자체의 폐업률 차이가 크게 반영된다.", "",
          "| 순위 | " + " | ".join(versions) + " |", "|---:|" + "---|" * len(versions)]
    ranks = {}
    for v in versions:
        s = runs[v]["site"].groupby("industry")["survival"].mean().sort_values(ascending=False)
        ranks[v] = [f"{i} ({x * 100:.1f}%)" for i, x in s.items()]
    for k in range(len(INDUSTRIES)):
        L.append(f"| {k + 1} | " + " | ".join(ranks[v][k] for v in versions) + " |")

    # 2
    L += ["", "## 2. 부산 남구, 예산 3천만 원으로 창업할 업종 추천", "",
          "예산은 공정위 브랜드별 창업 금액(2024 기준)으로 반영한다. **창업 금액 합계 = 가맹금 + 교육비 + 보증금 + 기타이며 "
          "인테리어·임대차 보증금·권리금은 포함되지 않는다** (실제 창업 비용보다 작다). 개인 창업은 이 데이터에 없다. "
          "남구 안에서 업종별 평균 생존 확률 순위는 아래와 같다.", "",
          "| 순위 | " + " | ".join(versions) + " |", "|---:|" + "---|" * len(versions)]
    for v in versions:
        s = runs[v]["site"]
        s = s[s["구"].astype(str) == "남구"].groupby("industry")["survival"].mean().sort_values(ascending=False)
        ranks[v] = [f"{i} ({x * 100:.1f}%)" for i, x in s.items()]
    for k in range(len(INDUSTRIES)):
        L.append(f"| {k + 1} | " + " | ".join(ranks[v][k] for v in versions) + " |")
    L += budget_section(30000)

    # 3
    L += ["", "## 3. 부산 남구 카페 차리기 좋은 지역 Top5 (점수)", "",
          "| 순위 | " + " | ".join(versions) + " |", "|---:|" + "---|" * len(versions)]
    tops = {}
    for v in versions:
        t = runs[v]["table"]
        t = t[(t["구"].astype(str) == "남구") & (t.industry == "카페")].sort_values("score", ascending=False).head(5)
        tops[v] = [f"{r.행정동명} ({r.score:.0f})" for r in t.itertuples()]
    for k in range(5):
        L.append(f"| {k + 1} | " + " | ".join(tops[v][k] if k < len(tops[v]) else "-" for v in versions) + " |")
    overlap = {v: len(set(x.split(" (")[0] for x in tops[v]) & set(x.split(" (")[0] for x in tops[versions[0]])) for v in versions[1:]}
    L += ["", "A_base와 겹치는 지역 수 (5개 중): " + ", ".join(f"{v} {n}개" for v, n in overlap.items())]

    # 4
    L += ["", "## 4. 전포동 vs 서면 (카페)", "", "서면은 법정동 부전동으로 본다.", "",
          "| | " + " | ".join(versions) + " |", "|---|" + "---:|" * len(versions)]
    rows = {"전포동": [], "서면(부전동)": [], "더 나은 곳": []}
    for v in versions:
        s = runs[v]["site"]
        a, na = score_of(s, runs[v]["table"], "카페", s.legal == "전포동")
        b, nb = score_of(s, runs[v]["table"], "카페", s.legal == "부전동")
        rows["전포동"].append(f"{a:.0f} ({na}곳)" if a is not None else "-")
        rows["서면(부전동)"].append(f"{b:.0f} ({nb}곳)" if b is not None else "-")
        rows["더 나은 곳"].append("전포동" if (a or 0) > (b or 0) else "서면")
    for k, vals in rows.items():
        L.append(f"| {k} | " + " | ".join(vals) + " |")

    # 5
    L += ["", "## 5. 전포동에 카페 차릴 건데 점수랑 그 이유", ""]
    for v in versions:
        r = runs[v]
        s = r["site"]
        mask = (s.legal == "전포동") & (s.industry == "카페")
        sc, n = score_of(s, r["table"], "카페", s.legal == "전포동")
        area = s[mask]
        if v == ENSEMBLE:
            parts = [contributions(runs[m]["models"], runs[m]["feats"], runs[m]["site"].loc[area.index]).mean() for m in r["members"]]
            contrib = pd.concat(parts, axis=1).mean(axis=1)  # 그 피처를 쓰는 버전들의 평균 기여도
        else:
            contrib = contributions(r["models"], r["feats"], area).mean()
        bad = contrib.sort_values(ascending=False).head(3)
        good = contrib.sort_values().head(3)
        L += [f"### {v}", f"점수 **{sc:.0f}점** (점포 자리 {n}곳, 생존 확률 중앙값 {area.survival.median() * 100:.1f}%)", "",
              "| 구분 | 요인 | 값 | 기여도 |", "|---|---|---|---:|"]
        for col, x in good.items():
            L.append(f"| 생존에 유리 | {col} | {describe(area, col)} | {x:+.3f} |")
        for col, x in bad.items():
            L.append(f"| 생존에 불리 | {col} | {describe(area, col)} | {x:+.3f} |")
        L.append("")

    # 6
    spec, feats, models, site = runs["E_all"]["feats"], None, None, runs["E_all"]["site"]
    zone = site[site.legal == "전포동"]
    cafe = zone[zone.industry == "카페"]
    snapshot = [r for r in load_rows("202512") if r["법정동명"] == "전포동"]
    major = Counter(r["상권업종대분류명"] for r in snapshot)
    minor = Counter(r["상권업종소분류명"] for r in snapshot)
    L += ["## 6. 전포동 상권 데이터 조회 (모델과 무관, 4개 버전 공통)", "",
          f"**유동(이동)** (행정동 단위, 2022-04~06 일평균 이동건수)", "",
          "| 지표 | 값 |", "|---|---:|"]
    for col in ["동_이동량_일평균", "이동_오전_일평균", "이동_오후_일평균", "이동_심야_일평균", "이동_대_인구비"]:
        L.append(f"| {col} | {describe(zone, col)} |")
    L += ["", f"**업종 분포** (2025-12 전포동 점포 {len(snapshot):,}곳)", "",
          "| 대분류 | 점포 수 |", "|---|---:|"]
    for k, n in major.most_common(6):
        L.append(f"| {k} | {n} |")
    L += ["", "| 우리 4업종 | 점포 수 |", "|---|---:|"] + [f"| {k} | {minor.get(k, 0)} |" for k in INDUSTRIES]
    L += ["", f"**경쟁 강도** (전포동 카페 {len(cafe)}곳 자리 기준, 2024-12)", "",
          "| 지표 | 중앙값 |", "|---|---:|"]
    for col in ["반경300m_동종업종수", "반경300m_전체점포수", "반경300m_밀도", "동업종_점포당일매출"]:
        L.append(f"| {col} | {describe(cafe, col)} |")

    out = ROOT / "docs" / "data" / f"demo_questions{OUT_SUFFIX}.md"
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"-> {out}")


if __name__ == "__main__":
    main()
