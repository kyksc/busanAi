"""참고(선택에 쓰지 않음): combined_model.py가 채택한 피처·설정(T_combo_all/features.json)으로 학습 범위만 바꿔 val을 잰다.
S1 38업종 연결만 / S2 38업종 연결+미연결 / S3 110업종 연결+미연결. 평가 모집단 여러 개와 S1 대비 쌍체 비교. 시험 구간 미사용."""
import json
import warnings

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score

import combined_model as c
import make_t_tuned as m

warnings.filterwarnings("ignore")
spec = json.load(open(m.VERS / "T_combo_all" / "features.json", encoding="utf-8"))
feats, params = spec["features"], spec["xgb_params"]
data, _ = c.load_all()
cats = {k: sorted(set().union(*[set(d[k].dropna().astype(str)) for d in data.values()])) for k in m.CAT_FEATURES}
tr_all = pd.concat([data[s] for s in ("train_2020", "train_2021", "train")], ignore_index=True)
va = data["val"]
y = (1 - va["survived"]).values
ind = va["업종"].values
matched = (va["매칭"] == 1).values
in38 = va["업종"].isin(c.IND38).values
old4 = np.isin(ind, c.OLD4)
preds = {}
for sc, name in (("S1", "S1 38업종 연결만"), ("S2", "S2 38업종 연결+미연결"), ("S3", "S3 110업종 연결+미연결")):
    tr = c.scope_rows(tr_all, sc)
    preds[name] = (m.predict(m.fit(tr, feats, cats, params), va, feats, cats), len(tr))
    print("학습 끝:", name, len(tr), flush=True)
pops = [("서비스 기준: 연결 38업종", matched & in38), ("그중 기존 4업종", matched & in38 & old4), ("연결 점포 110업종 전체", matched), ("연결 안 된 점포", ~matched),
        ("전체 모집단 (110업종, 미연결 포함)", np.ones(len(y), bool))]
base = preds["S1 38업종 연결만"][0]
for label, mask in pops:
    yy = y[mask]
    rng = np.random.default_rng(0)
    boots = [b for b in (rng.choice(len(yy), len(yy)) for _ in range(300)) if yy[b].min() != yy[b].max()]
    kk = int(round(yy.mean() * len(yy)))
    print(f"\n### {label} (val {mask.sum():,}행, 폐업률 {yy.mean():.1%})\n\n| 학습 범위 | 학습 행 | AUC [95% CI] | S1 대비 [쌍체 95% CI] | PR-AUC | F1 |\n|---|---:|---|---|---:|---:|")
    for name, (p, n) in preds.items():
        q = p[mask]
        auc = roc_auc_score(yy, q)
        lo, hi = np.percentile([roc_auc_score(yy[b], q[b]) for b in boots], [2.5, 97.5])
        if name.startswith("S1"):
            rel = "기준"
        else:
            dd = [roc_auc_score(yy[b], q[b]) - roc_auc_score(yy[b], base[mask][b]) for b in boots]
            rel = f"{auc - roc_auc_score(yy, base[mask]):+.4f} [{np.percentile(dd, 2.5):+.4f}, {np.percentile(dd, 97.5):+.4f}]"
        f1 = f1_score(yy, (q >= np.sort(q)[::-1][kk - 1]).astype(int))
        print(f"| {name} | {n:,} | {auc:.4f} [{lo:.4f}~{hi:.4f}] | {rel} | {average_precision_score(yy, q):.3f} | {f1:.3f} |", flush=True)
