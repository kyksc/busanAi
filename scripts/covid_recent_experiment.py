"""코로나 해를 빼고 최근 해로 학습하면 가장 최근 구간(2025-06 관측 -> 2026-06)에서 AUC가 오르는지 본다. 부산, 공통 20피처, 인허가 연결 점포.
학습 코호트의 라벨 구간은 모두 평가 관측 시점(2025-06) 이전에 끝난다 (T <= 2024-06). 시험 구간(2024-12 -> 2025-12)은 쓰지 않는다.
주의: 평가 코호트는 2026-06이 마지막 스냅샷이라 발행공백·지연재등록 보정이 빠져 폐업률이 높게 나온다.
실행: CITY=부산 QUARTERLY=1 EXTENDED=1 python covid_recent_experiment.py
"""
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

os.environ.setdefault("CITY", "부산")
os.environ.setdefault("QUARTERLY", "1")
os.environ.setdefault("EXTENDED", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import seoul_experiment as se  # noqa: E402
from build_labels import PAIRS, QUARTER_EXT_T  # noqa: E402

D = se.ROOT / "data" / "interim_q"


def main():
    cache, comp = {}, dict(PAIRS)
    data = {t: se.prep(se.seoul_split(t, comp[t], cache, D, "부산")) for t in QUARTER_EXT_T}
    sm = lambda d: d[d["인허가_매칭"] == 1].reset_index(drop=True)
    ev = sm(data["202506"])
    y = (1 - ev["survived"]).values
    train_ts = [t for t in QUARTER_EXT_T if t <= "202406"]
    allrows = pd.concat([sm(data[t]) for t in train_ts], ignore_index=True)
    groups = {
        "전체 (2020-12 ~ 2024-06 관측, 15개)": train_ts,
        "2022-12 이후만 (코로나 뒤, 7개)": [t for t in train_ts if t >= "202212"],
        "2023-06 이후만 (5개)": [t for t in train_ts if t >= "202306"],
        "2022-12까지만 (기존 학습 구간, 5개)": [t for t in train_ts if t <= "202212"],
    }
    rng = np.random.default_rng(0)
    boots = [rng.choice(len(y), len(y)) for _ in range(300)]
    preds = {}
    print(f"평가: 2025-06 관측 -> 2026-06, {len(ev):,}곳, 폐업률 {y.mean():.1%}\n")
    print("| 학습 구성 | 학습 행 | 피처 | AUC [95% CI] | 전체 대비 (쌍체 95% CI) | PR-AUC | F1 |\n|---|---:|---:|---|---|---:|---:|")
    for name, ts in groups.items():
        tr = pd.concat([sm(data[t]) for t in ts], ignore_index=True)
        preds[name] = (tr, se.fit_predict(tr.copy(), ev.copy(), se.CAT))
    base = preds[list(groups)[0]][1]
    for name, (tr, p) in preds.items():
        auc = se.roc_auc_score(y, p)
        lo, hi = se.boot(y, p)
        d = [se.roc_auc_score(y[b], p[b]) - se.roc_auc_score(y[b], base[b]) for b in boots if y[b].min() != y[b].max()]
        dl, dh = np.percentile(d, [2.5, 97.5])
        k = int(round(y.mean() * len(y)))
        f1 = se.f1_score(y, (p >= np.sort(p)[::-1][k - 1]).astype(int))
        print(f"| {name} | {len(tr):,} | {len(se.FEATS)} | {auc:.3f} [{lo:.3f}~{hi:.3f}] | {auc - se.roc_auc_score(y, base):+.3f} [{dl:+.3f}~{dh:+.3f}] | "
              f"{se.average_precision_score(y, p):.3f} | {f1:.3f} |", flush=True)
        if name != list(groups)[0]:
            ps = [se.fit_predict(allrows.sample(len(tr), random_state=r), ev.copy(), se.CAT) for r in (1, 2, 3)]
            q = np.mean(ps, axis=0)
            auc = se.roc_auc_score(y, q)
            d = [se.roc_auc_score(y[b], q[b]) - se.roc_auc_score(y[b], base[b]) for b in boots if y[b].min() != y[b].max()]
            dl, dh = np.percentile(d, [2.5, 97.5])
            print(f"|   같은 행 수 무작위 (전체에서 3회 평균) | {len(tr):,} | {len(se.FEATS)} | {auc:.3f} | {auc - se.roc_auc_score(y, base):+.3f} [{dl:+.3f}~{dh:+.3f}] | "
                  f"{se.average_precision_score(y, q):.3f} | - |", flush=True)


if __name__ == "__main__":
    main()
