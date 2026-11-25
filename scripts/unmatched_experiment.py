"""인허가 연결 안 된 점포까지 학습에 넣으면 오르는지 본다 (38업종 확장 학습셋, C:/busanAi-ext/data/processed).
T_tuned 설정, 피처 39개(T_tuned_all과 같음), 시드 3개. 검증 = 2023 관측 -> 2024. 시험 구간은 쓰지 않는다.
  A  연결 점포만 학습 (기준 T_tuned_all)
  B  연결 + 미연결 점포 모두 학습 (인허가 피처는 미연결 점포에서 결측)
  C  B + '인허가_매칭' 0/1을 피처로 추가 (연결 여부를 모델이 직접 본다)
  D  B에서 미연결 점포 가중치 0.5
평가: (1) 서비스 기준 = 연결 점포 52,324행(38업종), 그중 기존 4업종 (2) 참고: 미연결 포함 전체 73,786행. 쌍체 부트스트랩은 A 대비.
실행: python unmatched_experiment.py
"""
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score

import make_t_tuned as m

warnings.filterwarnings("ignore")
EXT = Path("C:/busanAi-ext/data/processed")
OLD4 = ["카페", "치킨", "편의점", "미용실"]


def main():
    raw = {s: m.add_features(pd.read_parquet(EXT / f"{s}.parquet")) for s in ("train_2020", "train_2021", "train", "val")}
    for d in raw.values():
        d["매칭"] = d["인허가_매칭"].astype(float)
    cats = {c: sorted(set().union(*[set(d[c].dropna()) for d in raw.values()])) for c in m.CAT_FEATURES}
    tr_all = pd.concat([raw[s] for s in ("train_2020", "train_2021", "train")], ignore_index=True)
    tr_m = tr_all[tr_all["매칭"] == 1]
    va_all = raw["val"]
    va_m = va_all[va_all["매칭"] == 1]
    print(f"학습 연결 {len(tr_m):,} / 전체 {len(tr_all):,} (미연결 폐업률 {(1 - tr_all[tr_all['매칭'] != 1]['survived']).mean():.1%}, 연결 {(1 - tr_m['survived']).mean():.1%}), "
          f"검증 연결 {len(va_m):,} / 전체 {len(va_all):,}", flush=True)
    F = m.FEATURES
    tr_all = tr_all.assign(인허가연결=tr_all["매칭"]); va_all = va_all.assign(인허가연결=va_all["매칭"])
    tr_m = tr_all[tr_all["매칭"] == 1]
    va_m = va_all[va_all["매칭"] == 1]
    w = np.where(tr_all["매칭"] == 1, 1.0, 0.5)

    def fit_pred(tr, feats, weight=None):
        import xgboost as xgb
        def prep(df):
            X = df[feats].copy()
            for c, v in cats.items():
                if c in X:
                    X[c] = pd.Categorical(X[c].astype(str), categories=[str(x) for x in v])
            return X
        Xt = prep(tr)
        ps = []
        for s in m.SEEDS:
            mo = xgb.XGBClassifier(tree_method="hist", enable_categorical=True, random_state=s, n_jobs=-1, **m.PARAMS)
            mo.fit(Xt, 1 - tr["survived"], sample_weight=weight)
            ps.append((mo, ))
        return [x[0] for x in ps], prep

    runs = {"A 연결 점포만 (기준)": (tr_m, F, None), "B 미연결 포함": (tr_all, F, None), "C B + 연결 여부 피처": (tr_all, F + ["인허가연결"], None),
            "D B, 미연결 가중치 0.5": (tr_all, F, w)}
    preds = {}
    for name, (tr, feats, weight) in runs.items():
        models, prep = fit_pred(tr, feats, weight)
        preds[name] = (np.mean([mo.predict_proba(prep(va_all))[:, 1] for mo in models], axis=0), len(tr), len(feats))
        print(f"학습 끝: {name}", flush=True)

    y_all = (1 - va_all["survived"]).values
    matched = (va_all["매칭"] == 1).values
    ind = va_all["업종"].astype(str).values
    for label, mask in (("서비스 기준: 연결 점포 38업종", matched), ("서비스 기준: 연결 점포 중 기존 4업종", matched & np.isin(ind, OLD4)),
                        ("참고: 미연결 포함 38업종 전체", np.ones(len(y_all), bool)), ("참고: 미연결 점포만", ~matched)):
        yy, ii = y_all[mask], ind[mask]
        rng = np.random.default_rng(0)
        boots = [b for b in (rng.choice(len(yy), len(yy)) for _ in range(500)) if yy[b].min() != yy[b].max()]
        ok = [i for i in np.unique(ii) if yy[ii == i].min() != yy[ii == i].max() and (ii == i).sum() >= 30]
        within = lambda q: np.average([roc_auc_score(yy[ii == i], q[ii == i]) for i in ok], weights=[(ii == i).sum() for i in ok])
        kk = int(round(yy.mean() * len(yy)))
        f1 = lambda q: f1_score(yy, (q >= np.sort(q)[::-1][kk - 1]).astype(int))
        base = preds["A 연결 점포만 (기준)"][0][mask]
        print(f"\n### {label} (평가 {mask.sum():,}행, 폐업률 {yy.mean():.1%})\n\n| 구성 | 학습 행 | 피처 | AUC [95% CI] | A 대비 [쌍체 95% CI] | 업종 내 가중평균 | PR-AUC | F1 |\n|---|---:|---:|---|---|---:|---:|---:|")
        for name, (p, n, nf) in preds.items():
            q = p[mask]
            auc = roc_auc_score(yy, q)
            lo, hi = np.percentile([roc_auc_score(yy[b], q[b]) for b in boots], [2.5, 97.5])
            dd = [roc_auc_score(yy[b], q[b]) - roc_auc_score(yy[b], base[b]) for b in boots]
            rel = "기준" if name.startswith("A") else f"{auc - roc_auc_score(yy, base):+.4f} [{np.percentile(dd, 2.5):+.4f}, {np.percentile(dd, 97.5):+.4f}]"
            print(f"| {name} | {n:,} | {nf} | {auc:.4f} [{lo:.4f}~{hi:.4f}] | {rel} | {within(q):.4f} | {average_precision_score(yy, q):.3f} | {f1(q):.3f} |", flush=True)


if __name__ == "__main__":
    main()
