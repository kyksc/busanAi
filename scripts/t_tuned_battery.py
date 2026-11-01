"""T_tuned(39피처, depth 6 설정)를 기준으로, 지금까지 AUC를 올리려고 한 시도를 다시 잰다.
기준: 학습 = 관측 2020~2022 인허가 연결 점포 41,560행, 검증 = 2023 관측 -> 2024 연결 점포 14,202행, 시드 3개 평균. 시험 구간은 쓰지 않는다.
모든 '기준 대비'는 같은 검증 점포의 쌍체 부트스트랩 95% 신뢰구간이다.
다시 재지 못한 것(별도 피처 재구성이 필요한 지역별 평균 매출, 부담금)은 맨 아래에 표시한다.
실행: python t_tuned_battery.py
"""
import os
import warnings

import numpy as np
import pandas as pd
import xgboost as xgb
from catboost import CatBoostClassifier
from lightgbm import LGBMClassifier
from pyproj import Transformer
from scipy.spatial import cKDTree
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score
from sklearn.model_selection import GroupKFold, KFold

import make_t_tuned as m

warnings.filterwarnings("ignore")
ROOT = m.ROOT
SPL = {"train_2020": "202012", "train_2021": "202112", "train": "202212", "val": "202312"}
FEATS, CATF, PARAMS = m.FEATURES, m.CAT_FEATURES, m.PARAMS


def load():
    raw = {s: pd.read_parquet(m.SRC / f"{s}.parquet") for s in SPL}
    nall = {s: pd.read_parquet(m.VERS / "N_allfeat" / f"{s}.parquet", columns=["상가업소번호", "인허가_업태"]) for s in SPL}
    out = {}
    for s, d in raw.items():
        d = m.add_features(d)
        d["split"] = s
        d = d.merge(nall[s].rename(columns={"인허가_업태": "업태N"}), on="상가업소번호", how="left")
        out[s] = d[d["인허가_매칭"] == 1].reset_index(drop=True)
    return out


def density_features(d, period):
    """반경 50·100m 안 전체/동종 점포 수 (관측 시점 전체 업종 스냅샷, 자기 자신 제외)."""
    snap = pd.read_csv(ROOT / "data" / "raw" / f"상가(상권)정보_부산_{period}.csv", dtype=str, encoding="utf-8-sig",
                       usecols=["상가업소번호", "상권업종소분류명", "경도", "위도"]).dropna()
    tr = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)
    sx, sy = tr.transform(snap["경도"].astype(float).values, snap["위도"].astype(float).values)
    tree = cKDTree(np.c_[sx, sy])
    px, py = tr.transform(d["경도"].astype(float).values, d["위도"].astype(float).values)
    pts = np.c_[px, py]
    sub = snap["상권업종소분류명"].values
    own = d["업종"].astype(str).values
    out = {}
    for r in (50, 100):
        nb = tree.query_ball_point(pts, r)
        out[f"반경{r}m_전체"] = np.array([len(x) - 1 for x in nb], float)
        out[f"반경{r}m_동종"] = np.array([sum(sub[j] == u for j in x) - 1 for x, u in zip(nb, own)], float)
    return pd.DataFrame(out, index=d.index)


KEYS = ["24시", "본점", "직영", "역", "시장", "대학", "병원", "타워", "빌딩", "센터", "플라자", "상가", "몰"]


def text_features(d):
    t = (d["상호명"].fillna("") + " " + d["도로명주소"].fillna("")).str.replace("프라자", "플라자")
    return pd.DataFrame({f"글자_{k}": t.str.contains(k, regex=False).astype(int) for k in KEYS}, index=d.index)


def cats_of(frames, feats_cat):
    return {c: sorted(set().union(*[set(d[c].dropna().astype(str)) for d in frames])) for c in feats_cat}


def _prep(df, feats, cats):
    X = df[feats].copy()
    for c, v in cats.items():
        if c in X:
            X[c] = pd.Categorical(X[c].astype(str), categories=v)
    return X


def xgb_fit_predict(tr, va, feats, cats, params=PARAMS, weight=None, seeds=(0, 1, 2)):
    Xt, Xv = _prep(tr, feats, cats), _prep(va, feats, cats)
    ps = []
    for s in seeds:
        mo = xgb.XGBClassifier(tree_method="hist", enable_categorical=True, random_state=s, n_jobs=-1, **params)
        mo.fit(Xt, 1 - tr["survived"], sample_weight=weight)
        ps.append(mo.predict_proba(Xv)[:, 1])
    return np.mean(ps, axis=0)


def lgbm_fit_predict(tr, va, feats, cats):
    Xt, Xv = _prep(tr, feats, cats), _prep(va, feats, cats)
    ps = []
    for s in (0, 1, 2):
        mo = LGBMClassifier(n_estimators=600, learning_rate=0.015, max_depth=6, num_leaves=31, subsample=0.8, subsample_freq=1, colsample_bytree=0.2,
                            min_child_samples=20, reg_lambda=20.0, min_split_gain=5.0, random_state=s, n_jobs=-1, verbose=-1)
        mo.fit(Xt, 1 - tr["survived"])
        ps.append(mo.predict_proba(Xv)[:, 1])
    return np.mean(ps, axis=0)


def cat_fit_predict(tr, va, feats, cat_cols):
    def prep(df):
        X = df[feats].copy()
        for c in cat_cols:
            X[c] = X[c].astype(str)
        return X
    Xt, Xv = prep(tr), prep(va)
    ps = []
    for s in (0, 1, 2):
        mo = CatBoostClassifier(boosting_type="Ordered", depth=6, learning_rate=0.03, iterations=600, l2_leaf_reg=20, rsm=0.2, random_seed=s,
                                thread_count=-1, verbose=0, cat_features=list(cat_cols))
        mo.fit(Xt, 1 - tr["survived"])
        ps.append(mo.predict_proba(Xv)[:, 1])
    return np.mean(ps, axis=0)


def rank_fit_predict(tr, va, feats, cats):
    Xt, Xv = _prep(tr, feats, cats), _prep(va, feats, cats)
    ps = []
    for s in (0, 1, 2):
        mo = xgb.XGBRanker(tree_method="hist", enable_categorical=True, objective="rank:pairwise", lambdarank_pair_method="mean", random_state=s, n_jobs=-1, **PARAMS)
        mo.fit(Xt, 1 - tr["survived"], qid=np.zeros(len(tr), int))
        ps.append(mo.predict(Xv))
    return np.mean(ps, axis=0)


def cox_fit_predict(tr, va, feats, cats, time):
    Xt, Xv = _prep(tr, feats, cats), _prep(va, feats, cats)
    ps = []
    for s in (0, 1, 2):
        mo = xgb.XGBRegressor(tree_method="hist", enable_categorical=True, objective="survival:cox", random_state=s, n_jobs=-1, **PARAMS)
        mo.fit(Xt, time)
        ps.append(mo.predict(Xv))
    return np.mean(ps, axis=0)


def follow_up_time(d):
    """폐업까지 걸린 햇수 (양수=폐업, 음수=관측 중단). 관측 2023-12 이전 스냅샷까지만 본다 (검증 정보 차단)."""
    ids = {p: set(pd.read_csv(ROOT / "data" / "raw" / f"상가(상권)정보_부산_{p}.csv", dtype=str, encoding="utf-8-sig", usecols=["상가업소번호"])["상가업소번호"])
           for p in ("202112", "202212", "202312")}
    t = np.zeros(len(d))
    for i, (sid, sp, surv) in enumerate(zip(d["상가업소번호"], d["split"], d["survived"])):
        start = {"train_2020": 2020, "train_2021": 2021, "train": 2022}[sp]
        if surv == 0:
            t[i] = 1.0
            continue
        t[i] = -(2023 - start)
        for k in range(start + 2, 2024):
            if sid not in ids[f"{k}12"]:
                t[i] = float(k - start)
                break
    return t


def main():
    D = load()
    tr = pd.concat([D[s] for s in ("train_2020", "train_2021", "train")], ignore_index=True)
    va = D["val"]
    y = (1 - va["survived"]).values
    cats = cats_of(list(D.values()), CATF)
    ind = va["업종"].astype(str).values
    is_fr = va["프랜차이즈여부"].fillna(0).values
    rng = np.random.default_rng(0)
    boots = [rng.choice(len(y), len(y)) for _ in range(400)]
    ok = lambda b: y[b].min() != y[b].max()
    inds = [i for i in np.unique(ind) if y[ind == i].min() != y[ind == i].max()]
    within = lambda q: np.average([roc_auc_score(y[ind == i], q[ind == i]) for i in inds], weights=[(ind == i).sum() for i in inds])
    kpos = int(round(y.mean() * len(y)))
    f1 = lambda q: f1_score(y, (q >= np.sort(q)[::-1][kpos - 1]).astype(int))
    base = xgb_fit_predict(tr, va, FEATS, cats)
    base_auc = roc_auc_score(y, base)
    print(f"기준 T_tuned: 학습 {len(tr):,} / 검증 {len(va):,} / 피처 {len(FEATS)} / AUC {base_auc:.4f}\n")
    print("| 시도 | 구분 | 학습 행 | 피처 | AUC | 기준 대비 [쌍체 95% CI] | 업종 내 가중평균 | PR-AUC | F1 |\n|---|---|---:|---:|---:|---|---:|---:|---:|")

    def row(name, kind, p, n_tr=len(tr), nf=len(FEATS)):
        d = [roc_auc_score(y[b], p[b]) - roc_auc_score(y[b], base[b]) for b in boots if ok(b)]
        print(f"| {name} | {kind} | {n_tr:,} | {nf} | {roc_auc_score(y, p):.4f} | {roc_auc_score(y, p) - base_auc:+.4f} [{np.percentile(d, 2.5):+.4f}, {np.percentile(d, 97.5):+.4f}] | "
              f"{within(p):.4f} | {average_precision_score(y, p):.3f} | {f1(p):.3f} |", flush=True)

    row("T_tuned (기준)", "기준", base)
    if not os.environ.get('PART2'):
        w = tr["split"].map({"train_2020": 1.0, "train_2021": 2.0, "train": 3.0}).values
        row("연도 가중치 1:2:3", "학습", xgb_fit_predict(tr, va, FEATS, cats, weight=w))
        pf = tr["프랜차이즈여부"].fillna(0).values
        p_sep = np.zeros(len(va))
        for flag in (0, 1):
            mk = is_fr == flag
            p_sep[mk] = xgb_fit_predict(tr[pf == flag], va[mk], FEATS, cats)
        row("개인·프랜차이즈 따로 학습", "학습", p_sep)
        row("  분리 + 단일 모델 0.5:0.5", "학습", 0.5 * p_sep + 0.5 * base)
        p_ind = np.zeros(len(va))
        for i in np.unique(ind):
            mk = ind == i
            p_ind[mk] = xgb_fit_predict(tr[tr["업종"].astype(str) == i], va[mk], FEATS, cats)
        row("업종별로 따로 학습 (4개)", "학습", p_ind)
        p_lgb = lgbm_fit_predict(tr, va, FEATS, cats)
        row("LightGBM", "학습", p_lgb)
        p_cat = cat_fit_predict(tr, va, FEATS, CATF)
        row("CatBoost Ordered", "학습", p_cat)
        row("XGBoost + CatBoost 평균", "학습", 0.5 * base + 0.5 * p_cat)
        row("XGBoost + LightGBM + CatBoost 평균", "학습", (base + p_lgb + p_cat) / 3)
        row("순위 학습 (rank:pairwise)", "학습", rank_fit_predict(tr, va, FEATS, cats))
        row("생존분석 (Cox)", "학습", cox_fit_predict(tr, va, FEATS, cats, follow_up_time(tr)))
    kt = tr["업태N"].astype(object).where(tr["업태N"].notna(), "없음").map(str)
    kv = va["업태N"].astype(object).where(va["업태N"].notna(), "없음").map(str)
    cats_k = {**cats, "업태": sorted(set(kt) | set(kv))}
    row("+ 인허가 업태", "새 정보", xgb_fit_predict(tr.assign(업태=kt), va.assign(업태=kv), FEATS + ["업태"], cats_k), nf=len(FEATS) + 1)
    dens = {}
    for name, d in (("tr", tr), ("va", va)):
        parts = []
        for s in d["split"].unique():
            sub = d[d["split"] == s]
            parts.append(density_features(sub, SPL[s]))
        dens[name] = pd.concat(parts).sort_index()
    dcols = list(dens["tr"].columns)
    row("+ 반경 50·100m 점포 수 (전체·동종)", "새 정보", xgb_fit_predict(tr.join(dens["tr"]), va.join(dens["va"]), FEATS + dcols, cats), nf=len(FEATS) + 4)
    tt, tv = text_features(tr), text_features(va)
    row("+ 이름·주소 글자 13개 (재구성)", "새 정보", xgb_fit_predict(tr.join(tt), va.join(tv), FEATS + list(tt.columns), cats), nf=len(FEATS) + 13)
    for frac in (0.1, 0.25, 0.5, 0.75):
        ps = [xgb_fit_predict(tr.sample(frac=frac, random_state=r), va, FEATS, cats) for r in (1, 2)]
        row(f"학습 데이터 {int(frac * 100)}% (무작위, 2회 평균)", "데이터 양", np.mean(ps, axis=0), n_tr=int(len(tr) * frac))
    for name, keys in (("2021+2022 관측만", ["train_2021", "train"]), ("2022 관측만", ["train"])):
        sub = tr[tr["split"].isin(keys)]
        row(name, "코로나 해 제외", xgb_fit_predict(sub, va, FEATS, cats), n_tr=len(sub))
        ps = [xgb_fit_predict(tr.sample(len(sub), random_state=r), va, FEATS, cats) for r in (1, 2)]
        row("  같은 행 수 무작위", "코로나 해 제외", np.mean(ps, axis=0), n_tr=len(sub))

    allm = pd.concat([tr, va], ignore_index=True)
    ya = (1 - allm["survived"]).values

    def cv(splitter, groups=None):
        aucs = []
        for a, b in splitter.split(allm, groups=groups):
            p = xgb_fit_predict(allm.iloc[a], allm.iloc[b], FEATS, cats)
            aucs.append(roc_auc_score(ya[b], p))
        return np.mean(aucs), np.std(aucs)
    print("\n평가 방식 (모델은 그대로): 같은 T_tuned를 평가 방법만 바꿔 잼")
    print("| 평가 방식 | 점포 | AUC (5겹 평균 ± 표준편차) |\n|---|---:|---|")
    print(f"| 시간 순서 (2020~22 학습 -> 2023 검증, 기준) | {len(va):,} | {base_auc:.4f} |", flush=True)
    a, s = cv(KFold(5, shuffle=True, random_state=0))
    print(f"| 전체를 섞어 5번 나누기 | {len(allm):,} | {a:.4f} ± {s:.4f} |", flush=True)
    a, s = cv(GroupKFold(5), groups=allm["상가업소번호"].values)
    print(f"| 섞되 같은 가게는 한쪽에만 | {len(allm):,} | {a:.4f} ± {s:.4f} |", flush=True)
    print("\n다시 재지 못한 것: 지역별 평균 매출(공정위), 가맹점 부담금 - 별도 피처 재구성 필요 (J_best 기준 결과: -0.009 유의 하락, 창업비용과 상관 0.95).")


if __name__ == "__main__":
    main()
