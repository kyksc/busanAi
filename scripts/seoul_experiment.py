"""서울 데이터 실험: 부산과 같은 설정(J_best XGBoost)으로 서울만, 부산만, 합쳐서 학습해 검증(2023->2024)만 본다. 시험(2024->2025)은 쓰지 않는다.
공통 피처 20개 = J_best 32개에서 서울에 자료가 없는 12개(역 2, 대로변, 인구 3, 업종경기 4, 브랜드 부산 2)를 뺀 것.
평가 모집단은 서비스 기준(인허가 연결 점포). 학습도 인허가 연결 점포만.
실행: CITY=서울 python seoul_experiment.py
"""
import os
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score

os.environ.setdefault("CITY", "서울")
warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import brand_features as bf  # noqa: E402
from build_labels import normalize_name  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SEOUL = ROOT / "data" / "interim_seoul"
SPLITS = {"202012": "train_2020", "202112": "train_2021", "202212": "train", "202312": "val", "202412": "test"}
BRAND = ["브랜드_매칭", "브랜드_가맹점수", "브랜드_폐점률", "브랜드_신규개점률", "브랜드_명의변경률", "브랜드_평균매출", "브랜드_면적당매출", "브랜드_창업비용", "브랜드_직영비율"]
FEATS = ["업종", "구", "행정동명", "반경300m_동종업종수", "반경300m_전체점포수", "반경300m_밀도", "동점포증감률", "업종점포증감률", "프랜차이즈여부",
         "인허가_영업연수", "인허가_시설면적"] + BRAND
CAT = ["업종", "구", "행정동명"]
PCT = ["동점포증감률", "업종점포증감률"]
PARAMS = dict(max_depth=3, learning_rate=0.015, n_estimators=600, subsample=0.7, colsample_bytree=0.25, min_child_weight=40)


def seoul_split(base, comp, cache, directory=None, city="서울"):
    directory = directory or SEOUL
    lic = pd.read_csv(directory / f"sangga_4industries_license_{base}_{comp}.csv", dtype=str, encoding="utf-8-sig", keep_default_na=False)
    tr = pd.read_csv(directory / f"sangga_4industries_trend_{base}_{comp}.csv", dtype=str, encoding="utf-8-sig", keep_default_na=False)
    cols = ["상가업소번호", "반경300m_전체점포수", "반경300m_동종업종수", "반경300m_밀도", "is_franchise", "동점포증감률", "업종점포증감률"]
    d = lic.merge(tr[cols], on="상가업소번호", how="left")
    stat_year = max(int(base[:4]) - 1, 2019)
    years = [y for y in (stat_year, stat_year - 1, stat_year - 2) if y >= 2019]
    for y in years:
        cache.setdefault(y, bf.load_stats(y))
    rows = []
    for name, ind, fr in zip(d["상호명"], d["상권업종소분류명"], d["is_franchise"]):
        r = None
        for y in years:
            r = bf.match(normalize_name(name), ind, cache[y], fr == "1")
            if r is not None:
                break
        rows.append(bf.stat_values(r) if r is not None else {"브랜드_매칭": 0})
    b = pd.DataFrame(rows)
    out = pd.DataFrame({"상가업소번호": d["상가업소번호"], "업종": d["상권업종소분류명"], "구": city + " " + d["시군구명"], "행정동명": city + " " + d["시군구명"] + " " + d["행정동명"],
                        "프랜차이즈여부": pd.to_numeric(d["is_franchise"], errors="coerce")})
    for c in ["반경300m_전체점포수", "반경300m_동종업종수", "반경300m_밀도", "동점포증감률", "업종점포증감률", "인허가_영업연수", "인허가_시설면적", "인허가_매칭"]:
        out[c] = pd.to_numeric(d[c], errors="coerce")
    for c in BRAND:
        out[c] = pd.to_numeric(b[c], errors="coerce") if c in b else np.nan
    out["survived"] = pd.to_numeric(d["survived"])
    out["city"] = city
    return out


def busan_split(name):
    d = pd.read_parquet(ROOT / "data" / "processed" / f"{name}.parquet")
    out = d[[c for c in FEATS if c not in ("구", "행정동명")] + ["인허가_매칭", "survived"]].copy()
    out["구"] = "부산 " + d["구"].astype(str)
    out["행정동명"] = "부산 " + d["구"].astype(str) + " " + d["행정동명"].astype(str)
    out["city"] = "부산"
    return out


def prep(d):
    d = d.copy()
    for c in PCT:
        d[c] = d[c].rank(pct=True)  # 도시·연도별 백분위
    return d


def fit_predict(train, valid, cats):
    for c in CAT:
        cs = sorted(set(train[c].astype(str)) | set(valid[c].astype(str)))
        train[c] = pd.Categorical(train[c].astype(str), categories=cs)
        valid[c] = pd.Categorical(valid[c].astype(str), categories=cs)
    ps = []
    for s in (0, 1, 2):
        m = xgb.XGBClassifier(tree_method="hist", enable_categorical=True, random_state=s, n_jobs=4, **PARAMS)
        m.fit(train[FEATS], 1 - train["survived"])
        ps.append(m.predict_proba(valid[FEATS])[:, 1])
    return np.mean(ps, axis=0)


def boot(y, p, n=300, seed=0):
    rng = np.random.default_rng(seed)
    idx = np.arange(len(y))
    out = []
    for _ in range(n):
        b = rng.choice(idx, len(idx))
        if y[b].min() != y[b].max():
            out.append(roc_auc_score(y[b], p[b]))
    return np.percentile(out, [2.5, 97.5])


def report(name, train, valid, p):
    y = (1 - valid["survived"]).values
    lo, hi = boot(y, p)
    k = int(round(y.mean() * len(y)))
    thr = np.sort(p)[::-1][k - 1]
    f1 = f1_score(y, (p >= thr).astype(int))
    print(f"| {name} | {len(train):,} | {len(valid):,} | {len(FEATS)} | {roc_auc_score(y, p):.3f} [{lo:.3f}~{hi:.3f}] | "
          f"{average_precision_score(y, p):.3f} | {f1:.3f} | {y.mean():.1%} |", flush=True)


def main():
    cache = {}
    S = {SPLITS[b]: seoul_split(b, c, cache) for b, c in [("202012", "202112"), ("202112", "202212"), ("202212", "202312"), ("202312", "202412")]}
    B = {n: busan_split(n) for n in ("train_2020", "train_2021", "train", "val")}
    for dct in (S, B):
        for k in dct:
            dct[k] = prep(dct[k])
    sm = lambda d: d[d["인허가_매칭"] == 1].reset_index(drop=True)
    s_tr = pd.concat([sm(S[k]) for k in ("train_2020", "train_2021", "train")], ignore_index=True)
    b_tr = pd.concat([sm(B[k]) for k in ("train_2020", "train_2021", "train")], ignore_index=True)
    s_va, b_va = sm(S["val"]), sm(B["val"])
    print("| 실험 | 학습 행 | 평가 행 | 피처 | AUC [95% CI] | PR-AUC | F1(상위 폐업률 비율) | 평가 폐업률 |\n|---|---:|---:|---:|---|---:|---:|---:|")
    both = pd.concat([s_tr, b_tr], ignore_index=True)
    for name, tr, va in [("서울만 학습 -> 서울 검증", s_tr, s_va), ("부산만 학습 -> 부산 검증 (같은 20피처)", b_tr, b_va),
                         ("서울+부산 학습 -> 부산 검증", both, b_va), ("서울+부산 학습 -> 서울 검증", both, s_va),
                         ("부산만 학습 -> 서울 검증", b_tr, s_va), ("서울만 학습 -> 부산 검증", s_tr, b_va)]:
        va = va.copy()
        p = fit_predict(tr.copy(), va, CAT)
        report(name, tr, va, p)


if __name__ == "__main__":
    main()
