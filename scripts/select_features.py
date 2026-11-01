"""
피처 그룹 전진 선택으로 "가장 성능이 좋은 조합"을 찾는다 (피처 수는 고려하지 않는다). xgboost 필요.

기준 구성 = make_versions.A (핵심 + 인허가 영업연수·면적). 후보 그룹을 하나씩 더해 보고 평가가 가장 오르는 그룹을 더한다.
평가 = 연도를 옮겨 가는 2개 폴드의 평균 AUC (인허가 매칭 점포만, 서비스 기준)
  폴드 1: 학습 2020·2021 관측 -> 평가 2022 관측 (train.parquet)
  폴드 2: 학습 2020·2021·2022 관측 -> 평가 2023 관측 (val.parquet)
테스트셋(test.parquet)은 쓰지 않는다. 폴드 2가 선택에 쓰이므로 최종 val AUC는 약간 낙관적이다.
한계: 정적 피처(공시지가, 이동, 시간 매출·생활인구, 임대료)는 2022 이전 시점에 미래 정보가 섞여 있어 이 평가에서 유리하게 나올 수 있다.
종료 조건: 어떤 그룹을 더해도 평균 AUC가 MIN_GAIN 이상 오르지 않으면 멈추고, 마지막에 더한 그룹을 하나씩 빼 보는 정리를 한 번 한다.
출력: docs/data/feature_selection.md, data/processed/versions/selection.json
"""
import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import roc_auc_score

from build_dataset import FEATURE_GROUPS, PERCENTILE_BY_YEAR
from make_versions import A, HOUSE, OUT_DIR

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"
SEEDS = (0, 1)
MIN_GAIN = 0.0005
FOLDS = [(["train_2020", "train_2021"], "train"), (["train_2020", "train_2021", "train"], "val")]
CANDIDATES = {"house": HOUSE, **{k: v for k, v in FEATURE_GROUPS.items() if k not in ("core", "license_basic")}}
CATEGORICAL = ["업종", "구", "인허가_업태"]


def load(split):
    d = pd.read_parquet(PROCESSED / f"{split}.parquet")
    for c in PERCENTILE_BY_YEAR:
        d[c] = d[c].rank(pct=True)
    return d[d["인허가_매칭"] == 1].reset_index(drop=True)


DATA = {s: load(s) for s in ["train_2020", "train_2021", "train", "val"]}
for c in CATEGORICAL:
    cats = sorted(set().union(*[set(d[c].dropna().astype(str)) for d in DATA.values()]))
    for d in DATA.values():
        d[c] = pd.Categorical(d[c].astype(str).where(d[c].notna()), categories=cats)


def score(feats):
    aucs = []
    for train_splits, eval_split in FOLDS:
        tr = pd.concat([DATA[s] for s in train_splits], ignore_index=True)
        ev = DATA[eval_split]
        preds = []
        for seed in SEEDS:
            m = xgb.XGBClassifier(max_depth=3, learning_rate=0.05, n_estimators=300, subsample=0.8, colsample_bytree=0.8,
                                  tree_method="hist", enable_categorical=True, random_state=seed)
            m.fit(tr[feats], 1 - tr["survived"])
            preds.append(m.predict_proba(ev[feats])[:, 1])
        aucs.append(roc_auc_score(1 - ev["survived"], np.mean(preds, axis=0)))
    return float(np.mean(aucs)), aucs


def main():
    t0 = time.time()
    current, groups_in = list(A), []
    best, folds = score(current)
    log = [f"기준 A_base: 평균 {best:.4f} (폴드 {folds[0]:.4f}, {folds[1]:.4f})"]
    print(log[-1], flush=True)
    history = [{"step": 0, "group": "A_base", "mean_auc": best, "folds": folds}]
    remaining = dict(CANDIDATES)
    step = 0
    while remaining:
        step += 1
        trials = {}
        for g, feats in remaining.items():
            trials[g] = score(current + [f for f in feats if f not in current])
            print(f"  [step {step}] + {g}: {trials[g][0]:.4f}  ({time.time() - t0:.0f}s)", flush=True)
        g_best = max(trials, key=lambda g: trials[g][0])
        gain = trials[g_best][0] - best
        if gain < MIN_GAIN:
            log.append(f"step {step}: 최고 후보 {g_best} 이득 {gain:+.4f} < {MIN_GAIN} -> 중단")
            print(log[-1], flush=True)
            break
        current += [f for f in remaining.pop(g_best) if f not in current]
        groups_in.append(g_best)
        best, folds = trials[g_best]
        log.append(f"step {step}: + {g_best} -> 평균 {best:.4f} (폴드 {folds[0]:.4f}, {folds[1]:.4f}), 이득 {gain:+.4f}")
        history.append({"step": step, "group": g_best, "mean_auc": best, "folds": folds, "gain": gain})
        print(log[-1], flush=True)

    # 정리: 더한 그룹을 하나씩 빼 본다
    for g in list(groups_in):
        reduced = [f for f in current if f not in CANDIDATES[g] or any(f in CANDIDATES[o] for o in groups_in if o != g)]
        s, _ = score(reduced)
        print(f"  [정리] - {g}: {s:.4f} (현재 {best:.4f})", flush=True)
        if s >= best + MIN_GAIN:
            current, best = reduced, s
            groups_in.remove(g)
            log.append(f"정리: {g} 제거 -> {s:.4f}")
            print(log[-1], flush=True)

    final, folds = score(current)
    sel = {"groups_added_to_A": groups_in, "features": current, "n_features": len(current),
           "mean_auc": final, "folds": folds, "history": history}
    (OUT_DIR / "selection.json").write_text(json.dumps(sel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = ["# 피처 조합 자동 선택 (전진 선택)", "",
             "`scripts/select_features.py`로 생성. 기준 A_base에 그룹을 하나씩 더해 평균 AUC가 가장 오르는 순서로 선택했다.",
             "평가: 폴드 1(학습 2020·2021 -> 평가 2022 관측), 폴드 2(학습 2020~2022 -> 평가 2023 val)의 평균 AUC, 인허가 매칭 점포, 시드 2개.",
             "테스트셋은 쓰지 않았다. 폴드 2가 선택에 쓰였으므로 val AUC는 약간 낙관적이다. 정적 피처(공시지가·이동·시간 매출·임대료)는 "
             "과거 시점에 미래 정보가 섞여 이 평가에서 유리할 수 있다.", "", "## 선택 과정", ""]
    lines += [f"- {x}" for x in log]
    lines += ["", f"## 최종 조합: A_base + {', '.join(groups_in) if groups_in else '(없음)'}",
              f"피처 {len(current)}개, 평균 AUC {final:.4f} (폴드 {folds[0]:.4f}, {folds[1]:.4f})", "",
              "선택된 그룹의 피처:", ""]
    for g in groups_in:
        lines.append(f"- **{g}**: {', '.join(CANDIDATES[g])}")
    (ROOT / "docs" / "data" / "feature_selection.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"완료 {time.time() - t0:.0f}s -> 그룹 {groups_in}, 피처 {len(current)}개, AUC {final:.4f}", flush=True)


if __name__ == "__main__":
    main()
