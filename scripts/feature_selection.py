"""지금까지 시험한 피처 묶음을 모두 모아 순열 중요도로 줄이고, 고른 조합을 38업종 T_tuned_all·B+C3+H와 비교한다.

후보 (모두 관측 시점 T까지의 값. 각 묶음 설명은 해당 실험 스크립트 docstring)
  기준 39개 중 38업종에서 늘 비어 있는 4개(이동_대_인구비 등)는 처음부터 뺀다
  feature_combo_experiment   K 동인구동태, B 건물, O OSM, C1 업종내상대, C2 경쟁압력, C3 비용대비수요, C4 과거폐업률
  neighborhood_experiment    G 배후인구, S 학교, A 어린이집, H 병원, U 버스, K 유치원
  floor_experiment           F 층별용도
고르기 (2022 구간만 쓴다: 관측 2020~2021 학습 -> 2022 관측 평가)
  1) 남은 피처로 시드 3개 학습
  2) 2022 평가셋에서 피처마다 값을 섞어(2회) AUC가 얼마나 떨어지는지 잰다 (업종·구는 항상 남긴다)
  3) 떨어짐이 0 이하인 피처를 빼고 1)로. 뺄 것이 없거나 5회가 되면 멈춘다
확인 (val 구간: 관측 2020~2022 학습 -> 2023 관측 평가). 고르기에 쓰지 않은 구간이다. 시드 3개, 쌍체 부트스트랩 95% CI
  2022 구간 결과도 같이 내지만 고르기에 쓴 구간이라 낙관적이다. 시험 구간(test)은 쓰지 않는다
출력: data/interim/feature_selection.json (라운드별 중요도·선택 피처), 결과표는 표준출력
실행: .venv/Scripts/python.exe scripts/feature_selection.py
"""
import json

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

import feature_combo_experiment as fc
import floor_experiment as fe
import kosis_feature_experiment as kx
import make_t_tuned as m
import neighborhood_experiment as nb

SPLITS = fc.SPLITS
EMPTY = ["이동_대_인구비", "동업종_점포당일매출", "업종관련_점포당이동량", "동업종_매출_대_인구"]
OUT = fc.CACHE / "feature_selection.json"


def load():
    data = fc.build()
    for s, d in data.items():
        data[s] = d[d["건물_상태"] == "정상"].reset_index(drop=True)
    lots, (by_year, anyv) = fe.floor_lots(), fc.store_lots()
    for s, d in data.items():
        key = d["상가업소번호"].map(by_year.get(SPLITS[s], {})).fillna(d["상가업소번호"].map(anyv))
        data[s] = pd.concat([d, lots.reindex(key.values).reset_index(drop=True).set_index(d.index)], axis=1)
    return nb.add_features(data)


def candidates(data):
    groups = fc.groups_of(data) | {"G": nb.G_COLS, "S": nb.S_COLS, "A": nb.A_COLS, "H": nb.H_COLS, "U": nb.U_COLS,
                                    "K유치원": nb.K_COLS, "F": fe.F_COLS}
    base = [f for f in m.FEATURES if f not in EMPTY]
    pool = base + [c for cols in groups.values() for c in cols if c not in base]
    return list(dict.fromkeys(pool)), groups


def cats_of(data):
    return {c: sorted(set().union(*[set(d[c].dropna()) for d in data.values()])) for c in m.CAT_FEATURES}


def permutation(models, va, feats, cats, y, repeats=2):
    base = roc_auc_score(y, m.predict(models, va, feats, cats))
    rng = np.random.default_rng(0)
    out = {}
    for f in feats:
        if f in m.CAT_FEATURES:
            continue
        drops = []
        for _ in range(repeats):
            x = va.copy()
            x[f] = x[f].values[rng.permutation(len(x))]
            drops.append(base - roc_auc_score(y, m.predict(models, x, feats, cats)))
        out[f] = float(np.mean(drops))
    return base, out


def main():
    data = load()
    pool, groups = candidates(data)
    cats = cats_of(data)
    train_splits, eval_split, _ = kx.WINDOWS["2022"]
    tr = pd.concat([data[s] for s in train_splits], ignore_index=True)
    va = data[eval_split]
    y = (1 - va["survived"]).values
    print(f"후보 {len(pool)}개, 고르기 학습 {len(tr):,}행 -> 평가 {len(va):,}행", flush=True)

    feats, log = list(pool), []
    for rnd in range(1, 6):
        models = m.fit(tr, feats, cats, m.PARAMS, seeds=m.SEEDS)
        auc, imp = permutation(models, va, feats, cats, y)
        drop = sorted([f for f, v in imp.items() if v <= 0], key=imp.get)
        log.append({"라운드": rnd, "피처수": len(feats), "AUC_2022": auc, "중요도": imp, "뺀것": drop})
        print(f"라운드 {rnd}: 피처 {len(feats)}개, 2022 AUC {auc:.4f}, 빼기 {len(drop)}개 {drop}", flush=True)
        if not drop:
            break
        feats = [f for f in feats if f not in drop]
    OUT.write_text(json.dumps({"선택": feats, "라운드": log}, ensure_ascii=False, indent=1), encoding="utf-8")
    top = sorted(log[-1]["중요도"].items(), key=lambda kv: -kv[1])
    print("\n선택 피처 중요도 (마지막 라운드, 2022 AUC 떨어짐)")
    for f, v in top:
        print(f"  {f}: {v:+.4f}")

    bc3h = m.FEATURES + groups["B 건물"] + fc.C_GROUPS["C3 비용대비수요"] + nb.H_COLS
    configs = {"기준 T_tuned_all": m.FEATURES, "B + C3 + H": bc3h, f"후보 전부": pool, f"선택": feats}
    for w in ("val", "2022"):
        preds = {}
        for n, f in configs.items():
            preds[n] = (fc.run(data, w, f, m.SEEDS), len(f))
            print(f"  {w} {n} 학습 끝", flush=True)
        fc.report(data, w, preds, "기준 T_tuned_all")
        if w == "val":
            print("\n(같은 예측, B + C3 + H 대비)")
            fc.report(data, w, preds, "B + C3 + H")


if __name__ == "__main__":
    main()
