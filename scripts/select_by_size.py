"""
피처 수를 5개씩 올려 가며(20, 25, 30, ...) 크기별 최고 조합을 찾는다. xgboost 필요.

방법: select_features_fine.py와 같다. 중복 제거 후 후보 전체에서 시작해, 중요도(gain)가 낮은 피처부터 빼며
목표 크기(50, 45, ..., 20)마다 멈추고 그 크기의 조합으로 평가한다. 조합은 큰 크기에서 작은 크기로 포함 관계(nested)다.
평가: 폴드 1(학습 2020·2021 -> 평가 2022 관측), 폴드 2(학습 2020~2022 -> 평가 2023 val)의 평균 AUC, 검증 점포 전체(PRD 지표).
테스트셋은 쓰지 않는다. val이 선택(중요도 순서)에 쓰이진 않았지만 폴드 2가 평가라 val AUC는 약간 낙관적이다.
입력: data/processed/*.parquet. 출력: docs/data/best_by_size.md, docs/data/best_by_size.json
"""
import json
import time
from pathlib import Path

import pandas as pd

import select_features_fine as S

ROOT = Path(__file__).resolve().parent.parent
STEP = 5
LOW = 15  # 비교용으로 16에 가까운 크기 15까지 같이 잰다
START_MAX = 100


def main():
    t0 = time.time()
    kept, _ = S.remove_duplicates()
    print(f"후보 {len(S.POOL)}개 -> 중복 제거 후 {len(kept)}개 ({time.time() - t0:.0f}s)", flush=True)
    targets = [k for k in range(START_MAX, LOW - 1, -STEP) if k < len(kept)]
    if len(kept) not in targets:
        targets = [len(kept)] + targets
    feats, rows = list(kept), []
    for k in targets:
        # 목표 크기까지 중요도가 낮은 것부터 빼기 (한 번에 최대 8%)
        while len(feats) > k:
            _, _, _, imp = S.fit_eval(feats, with_importance=True)
            n_drop = min(max(1, int(len(feats) * S.DROP_FRACTION)), len(feats) - k)
            drop = imp.sort_values().index[:n_drop].tolist()
            feats = [f for f in feats if f not in drop]
        score, folds, matched, _ = S.fit_eval(feats)
        rows.append({"n": len(feats), "auc": score, "folds": folds, "matched_auc": matched, "features": list(feats)})
        print(f"[{len(feats):3d}개] 평균 AUC {score:.4f} (폴드 {folds[0]:.4f}, {folds[1]:.4f}) | 매칭 점포만 {matched:.4f} ({time.time() - t0:.0f}s)", flush=True)

    # 방법 2: A_base 16개를 고정하고, 남은 후보 전체와 함께 학습한 중요도가 높은 순서로 5개씩 늘린다 (전진 선택)
    from make_versions import VERSIONS
    base = [f for f in VERSIONS["A_base"] if f in kept]
    fwd, cur = [], list(base)
    for k in sorted(k for k in range(20, START_MAX + 1, STEP) if k < len(kept)):
        while len(cur) < k:
            rest = [f for f in kept if f not in cur]
            _, _, _, imp = S.fit_eval(cur + rest, with_importance=True)
            n_add = min(5, k - len(cur)) if len(cur) >= 20 else k - len(cur)
            cur += imp[rest].sort_values(ascending=False).index[:n_add].tolist()
        score, folds, matched, _ = S.fit_eval(cur)
        fwd.append({"n": len(cur), "auc": score, "folds": folds, "matched_auc": matched, "features": list(cur)})
        print(f"[전진 {len(cur):3d}개] 평균 AUC {score:.4f} (폴드 {folds[0]:.4f}, {folds[1]:.4f}) | 매칭 점포만 {matched:.4f} ({time.time() - t0:.0f}s)", flush=True)
    score, folds, matched, _ = S.fit_eval(base)
    fwd.insert(0, {"n": len(base), "auc": score, "folds": folds, "matched_auc": matched, "features": list(base)})

    rows = sorted(rows, key=lambda r: r["n"])
    best = max(rows, key=lambda r: r["auc"])
    (ROOT / "docs" / "data" / "best_by_size.json").write_text(
        json.dumps({"after_dedup": len(kept), "step": STEP, "sizes": rows, "best_n": best["n"], "forward": fwd}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = ["# 피처 수별 최고 조합 (5개씩 증가)", "",
             "`scripts/select_by_size.py`로 생성. 중복 제거 후 후보 %d개에서 중요도가 낮은 피처부터 빼며 크기마다 평가했다." % len(kept),
             "평가: 폴드 1(학습 2020·2021 -> 평가 2022 관측), 폴드 2(학습 2020~2022 -> 평가 2023 val)의 평균 AUC, 검증 점포 전체(PRD 지표). 테스트셋 미사용.", "",
             "| 피처 수 | 평균 AUC | 폴드 1 | 폴드 2(val) | 매칭 점포만 |", "|---:|---:|---:|---:|---:|"]
    lines += [f"| {r['n']} | {r['auc']:.4f} | {r['folds'][0]:.4f} | {r['folds'][1]:.4f} | {r['matched_auc']:.4f} |" for r in rows]
    lines += ["", f"가장 높은 평균 AUC: {best['n']}개 ({best['auc']:.4f})", "",
              "## 방법 2: A_base 16개 고정 + 전진 선택", "",
              "| 피처 수 | 평균 AUC | 폴드 1 | 폴드 2(val) | 매칭 점포만 |", "|---:|---:|---:|---:|---:|"]
    lines += [f"| {r['n']} | {r['auc']:.4f} | {r['folds'][0]:.4f} | {r['folds'][1]:.4f} | {r['matched_auc']:.4f} |" for r in fwd]
    pf = set()
    for r in fwd:
        added = [f for f in r["features"] if f not in pf]
        lines += ["", f"### 전진 {r['n']}개 (추가 {len(added)}개)", "", ", ".join(added)]
        pf = set(r["features"])
    lines += ["", "## 방법 1: 후진 제거 (중요도 낮은 것부터 제거, 포함 관계)", ""]
    prev = set()
    for r in rows:
        added = [f for f in r["features"] if f not in prev]
        lines += [f"## {r['n']}개 (이전 크기에 추가된 {len(added)}개)", "", ", ".join(added) if prev else ", ".join(r["features"]), ""]
        prev = set(r["features"])
    (ROOT / "docs" / "data" / "best_by_size.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"완료 {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
