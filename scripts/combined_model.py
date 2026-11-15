"""새로 받은 자료와 확장 업종·미연결 점포를 조합한 모델 (T_combo_all). 110업종 확장 학습셋(C:/busanAi-ext2) 위에서,
선택은 모두 학습 연도 안의 시간순 폴드 2개로 하고 val(2023 -> 2024)은 마지막에 한 번만 잰다. 시험 구간은 선택·평가에 쓰지 않는다.
  폴드 A: 학습 2020 관측 -> 평가 2021 관측,  폴드 B: 학습 2020~2021 관측 -> 평가 2022 관측
  평가 모집단(서비스 기준) = 인허가 연결 점포 중 38업종 (인허가 연결률 50% 이상 업종)
단계
  1. 학습 범위: S1 38업종 연결 점포만(기준 T_tuned_all) / S2 38업종 연결+미연결 / S3 110업종 연결+미연결 -> 폴드 평균 AUC가 가장 높은 것
  2. 피처 묶음: Q 분기 변화, P 자리 이력, D 행정동 면적·밀도, K1~K5 KOSIS (동 인구동태, 동 외국인, 구 사업자동태, 구 인구이동, 구 소득)
     -> 두 폴드 모두 오르고 평균 +0.0005 이상인 묶음만
  3. XGBoost 설정 탐색 (T_tuned 설정 + 무작위 N개)
  4. val 한 번: T_tuned(4업종만), T_tuned_all(기준), 조합 모델. 같은 점포 쌍체 비교
  5. 채택 구성으로 관측 2020~2024 전체 학습 (서비스용, 시험 구간 포함이라 AUC 없음)
실행: python combined_model.py [무작위 설정 수=8]
출력: 콘솔 표, data/processed/versions/T_combo_all/ (models, models_all_years, features.json, selection_log.json)
"""
import json
import re
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score

import kosis_feature_experiment as k
import make_t_tuned as m

warnings.filterwarnings("ignore")
EXT2 = Path("C:/busanAi-ext2/data")
OUT = m.VERS / "T_combo_all"
N_CAND = int(sys.argv[1]) if len(sys.argv) > 1 else 8
OLD4 = k.OLD4
SPLITS = {"train_2020": 2020, "train_2021": 2021, "train": 2022, "val": 2023, "test": 2024}
QF = ["분기_등장분기수", "분기_최근폐업_전체"  # 분기_상호변경은 2020~2022 학습 구간에서 전부 0이라(원본 상호명 갱신 시점 차이) 뺀다
      , "분기_최근폐업_동종", "분기_최근신규_전체", "분기_최근신규_동종", "분기_동업종증감"]
PF = ["자리_이전폐업수", "자리_이전평균영업월", "자리_마지막폐업후경과월", "자리_이전기록수"]
DF = ["동면적_km2", "동_점포밀도", "동_인구밀도"]
IND38 = [i for i, v in json.load(open("C:/busanAi-ext/screen.json", encoding="utf-8")).items() if v["rate"] >= 0.5]


def load_all():
    data = {}
    for s, y in SPLITS.items():
        d = m.add_features(pd.read_parquet(EXT2 / "processed" / f"{s}.parquet"))
        nf = pd.read_parquet(EXT2 / f"new_features_{s}.parquet")
        d["상가업소번호"] = d["상가업소번호"].astype(str)
        nf["상가업소번호"] = nf["상가업소번호"].astype(str)
        d = d.merge(nf, on="상가업소번호", how="left")
        d["연도"] = y
        d["구"] = d["구"].astype(str).map(k.norm_gu)
        d["동"] = d["행정동명"].map(k.norm_dong)
        d["매칭"] = pd.to_numeric(d["인허가_매칭"], errors="coerce").fillna(0)
        d["업종"] = d["업종"].astype(str)
        data[s] = d.reset_index(drop=True)
    pop, gpop = k.dong_population(), k.gu_population()
    groups = {"K1 동인구동태": k.g1(pop), "K2 동외국인": k.g2(pop), "K3 구사업자동태": k.g3(), "K4 구인구이동": k.g4(gpop), "K5 구소득": k.g5()}
    cols = {"Q 분기변화": QF, "P 자리이력": PF, "D 동면적·밀도": DF}
    for name, (tab, keys) in groups.items():
        cols[name] = [c for c in tab.columns if c not in keys]
        tab = tab.drop_duplicates(keys)
        for s in data:
            data[s] = data[s].merge(tab, on=keys, how="left")
    return data, cols


def scope_rows(d, scope):
    if scope == "S1":
        return d[(d["매칭"] == 1) & d["업종"].isin(IND38)]
    if scope == "S2":
        return d[d["업종"].isin(IND38)]
    return d


def eval_set(d):
    return d[(d["매칭"] == 1) & d["업종"].isin(IND38)]


def fold_auc(data, cats, feats, params, scope, folds, seeds):
    res = []
    for train_keys, ev_key in folds:
        tr = scope_rows(pd.concat([data[s] for s in train_keys], ignore_index=True), scope)
        ev = eval_set(data[ev_key])
        p = m.predict(m.fit(tr, feats, cats, params, seeds=seeds), ev, feats, cats)
        res.append(roc_auc_score(1 - ev["survived"], p))
    return res


def sample_params(rng):
    return dict(max_depth=int(rng.choice([5, 6, 7, 8])), learning_rate=float(rng.choice([0.01, 0.015, 0.02])), n_estimators=int(rng.choice([600, 900, 1200])),
                subsample=float(rng.choice([0.7, 0.8, 0.9])), colsample_bytree=float(rng.choice([0.2, 0.3, 0.4])), min_child_weight=int(rng.choice([10, 20, 40])),
                reg_lambda=float(rng.choice([5.0, 20.0, 50.0])), gamma=float(rng.choice([0.0, 2.0, 5.0])))


def main():
    t0 = time.time()
    log = {}
    data, cols = load_all()
    cats = {c: sorted(set().union(*[set(d[c].dropna().astype(str)) for d in data.values()])) for c in m.CAT_FEATURES}
    print(f"[{time.time() - t0:.0f}s] " + ", ".join(f"{s} {len(d):,}(연결 {int((d['매칭'] == 1).sum()):,}, 38업종 연결 {len(eval_set(d)):,})" for s, d in data.items()), flush=True)
    folds = [(("train_2020",), "train_2021"), (("train_2020", "train_2021"), "train")]
    base = list(m.FEATURES)

    # 1. 학습 범위
    res = {}
    for sc, desc in (("S1", "38업종 연결만"), ("S2", "38업종 연결+미연결"), ("S3", "110업종 연결+미연결")):
        r = fold_auc(data, cats, base, m.PARAMS, sc, folds, (0, 1))
        res[sc] = r
        print(f"  범위 {sc} {desc}: A {r[0]:.4f} B {r[1]:.4f} 평균 {np.mean(r):.4f}  [{time.time() - t0:.0f}s]", flush=True)
    scope = max(res, key=lambda s: np.mean(res[s]))
    log["scope"] = {s: r for s, r in res.items()}
    print(f"채택 범위: {scope}", flush=True)

    # 2. 피처 묶음
    b = res[scope]
    chosen, rows = [], []
    for name, c in cols.items():
        r = fold_auc(data, cats, base + c, m.PARAMS, scope, folds, (0, 1))
        dlt = [r[0] - b[0], r[1] - b[1]]
        keep = dlt[0] > 0 and dlt[1] > 0 and np.mean(dlt) >= 0.0005
        rows.append({"group": name, "n": len(c), "foldA": dlt[0], "foldB": dlt[1], "chosen": bool(keep)})
        if keep:
            chosen += c
        print(f"  {name}: A {dlt[0]:+.4f} / B {dlt[1]:+.4f} -> {'채택' if keep else '제외'}  [{time.time() - t0:.0f}s]", flush=True)
    feats = base + chosen
    log["groups"], log["added"] = rows, chosen
    print(f"채택 피처 {len(chosen)}개 -> 총 {len(feats)}개", flush=True)

    # 3. 설정 탐색
    rng = np.random.default_rng(7)
    cands = [("T_tuned 설정", dict(m.PARAMS))] + [(f"후보{i + 1}", sample_params(rng)) for i in range(N_CAND)]
    scored = []
    for name, p in cands:
        r = fold_auc(data, cats, feats, p, scope, folds, (0,))
        scored.append((float(np.mean(r)), r, name, p))
        print(f"  {name}: A {r[0]:.4f} B {r[1]:.4f} 평균 {np.mean(r):.4f} {p}  [{time.time() - t0:.0f}s]", flush=True)
    scored.sort(key=lambda x: -x[0])
    best = scored[0][3]
    log["search"] = [{"name": n, "mean": s, "folds": r, "params": p} for s, r, n, p in scored]
    print(f"채택 설정: {scored[0][2]} {best}", flush=True)

    # 4. val 한 번
    tr_all = pd.concat([data[s] for s in ("train_2020", "train_2021", "train")], ignore_index=True)
    va = data["val"]
    ev = eval_set(va)
    y = (1 - ev["survived"]).values
    ind = ev["업종"].values
    is4 = np.isin(ind, OLD4)
    OUT.mkdir(parents=True, exist_ok=True)
    tr_s1 = scope_rows(tr_all, "S1")
    tr_s4 = tr_s1[tr_s1["업종"].isin(OLD4)]
    p4 = m.predict(m.fit(tr_s4, base, cats, m.PARAMS), ev, base, cats)
    pb = m.predict(m.fit(tr_s1, base, cats, m.PARAMS), ev, base, cats)
    tr_c = scope_rows(tr_all, scope)
    models = m.fit(tr_c, feats, cats, best, save_dir=OUT / "models")
    pc = m.predict(models, ev, feats, cats)
    out = {"T_tuned (4업종만)": (p4, len(tr_s4), len(base)), "T_tuned_all (기준)": (pb, len(tr_s1), len(base)), f"T_combo_all ({scope}, {len(feats)}피처)": (pc, len(tr_c), len(feats))}
    for label, mask in (("38업종 연결 점포", np.ones(len(y), bool)), ("기존 4업종", is4)):
        yy, ii = y[mask], ind[mask]
        rr = np.random.default_rng(0)
        boots = [bb for bb in (rr.choice(len(yy), len(yy)) for _ in range(500)) if yy[bb].min() != yy[bb].max()]
        ok = [i for i in np.unique(ii) if yy[ii == i].min() != yy[ii == i].max() and (ii == i).sum() >= 30]
        within = lambda q: np.average([roc_auc_score(yy[ii == i], q[ii == i]) for i in ok], weights=[(ii == i).sum() for i in ok])
        kk = int(round(yy.mean() * len(yy)))
        f1 = lambda q: f1_score(yy, (q >= np.sort(q)[::-1][kk - 1]).astype(int))
        bs = pb[mask]
        print(f"\n### {label} (val {mask.sum():,}행, 폐업률 {yy.mean():.1%})\n\n| 모델 | 학습 행 | 피처 | AUC [95% CI] | T_tuned_all 대비 [쌍체 95% CI] | 업종 내 가중평균 | PR-AUC | F1 |\n|---|---:|---:|---|---|---:|---:|---:|")
        for name, (p, n, nf) in out.items():
            q = p[mask]
            auc = roc_auc_score(yy, q)
            lo, hi = np.percentile([roc_auc_score(yy[bb], q[bb]) for bb in boots], [2.5, 97.5])
            dd = [roc_auc_score(yy[bb], q[bb]) - roc_auc_score(yy[bb], bs[bb]) for bb in boots]
            rel = "기준" if name.startswith("T_tuned_all") else f"{auc - roc_auc_score(yy, bs):+.4f} [{np.percentile(dd, 2.5):+.4f}, {np.percentile(dd, 97.5):+.4f}]"
            print(f"| {name} | {n:,} | {nf} | {auc:.4f} [{lo:.4f}~{hi:.4f}] | {rel} | {within(q):.4f} | {average_precision_score(yy, q):.3f} | {f1(q):.3f} |", flush=True)
        if label == "기존 4업종":
            for name, (p, _, _) in out.items():
                print(f"  {name}: " + ", ".join(f"{i} {roc_auc_score(yy[ii == i], p[mask][ii == i]):.4f}" for i in OLD4))
    # 참고: 연결 여부와 업종 범위별 AUC (조합 모델)
    pall = m.predict(models, va, feats, cats)
    yv = (1 - va["survived"]).values
    print("\n참고 (조합 모델, val): ", end="")
    for lab, mk in (("연결 38업종", ((va["매칭"] == 1) & va["업종"].isin(IND38)).values), ("연결 전체", (va["매칭"] == 1).values), ("미연결", (va["매칭"] != 1).values), ("전체 모집단", np.ones(len(yv), bool))):
        print(f"{lab} {roc_auc_score(yv[mk], pall[mk]):.4f} (n={mk.sum():,}); ", end="")
    print()

    # 5. 서비스용 전체 학습
    full = scope_rows(pd.concat([data[s] for s in SPLITS], ignore_index=True), scope)
    cats5 = {c: sorted(set().union(*[set(d[c].dropna().astype(str)) for d in data.values()])) for c in m.CAT_FEATURES}
    m.fit(full, feats, cats5, best, save_dir=OUT / "models_all_years")
    spec = {"version": "T_combo_all", "scope": scope, "features": feats, "added": chosen, "xgb_params": best, "categorical": m.CAT_FEATURES, "categories": cats,
            "percentile_by_year": m.PCT, "industries_38": IND38, "val_auc_38": float(roc_auc_score(y, pc)), "val_auc_old4": float(roc_auc_score(y[is4], pc[is4])),
            "selection": "학습 연도 안 시간순 폴드 2개 (val·시험 미사용)", "xgboost_version": m.xgb.__version__}
    (OUT / "features.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "selection_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n저장: {OUT} (총 {time.time() - t0:.0f}초)")


if __name__ == "__main__":
    main()
