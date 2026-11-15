"""골목형 별칭 구역(해리단길 등) 점수표 → model/alias_scores.json

⚠️ 모델 담당이 재학습해 서빙 모델(model/)이 바뀌면 이 스크립트도 다시 실행한다 (동 점수표 area_scores.json 과 짝).

방식은 동 점수표(notebooks/11_area_scores.ipynb)와 같다. 다른 점은 묶는 단위만 '행정동' 대신 '별칭 구역'.
  1. 2024-12 점포 자리별 서빙 모델 예측 (영업연수 0, 면적 업종 중앙값, 브랜드 미입력, 개인/프랜차이즈 두 설정)
  2. 구역(backend/data/alias_areas.geojson) 안 자리의 생존 확률 중앙값
  3. 점수 = 같은 업종·같은 프랜차이즈 설정의 '동 중앙값' 중 구역 중앙값 이하인 비율 × 100
     → 동 점수와 같은 잣대라 '해리단길 카페 72점 vs 우1동 카페 58점' 처럼 바로 비교된다
  4. 구역 안 같은 업종 자리가 MIN_SITES(10)곳 미만이면 행을 만들지 않는다 → 백엔드가 동 점수로 대신 답한다
  5. 요인 = 구역 자리들의 SHAP 평균 상위 3개 (값은 구역 중앙값), predict() 와 같은 형식
실행 전 검증: 같은 코드로 동 점수표를 다시 계산해 model/area_scores.json 과 점수가 같은지 확인한다.

실행 (pandas·pyarrow·shapely·xgboost==backend/requirements.txt 버전):
  python scripts/build_alias_scores.py
  # 모델 파일(xgb_s*.json)은 git 에 없다. model/ 에 없으면 ALIAS_MODEL_FILES 폴더(기본: data/processed/T_bc3h 최종/models)에서 찾는다
  # 2024-12 자리 데이터는 ALIAS_DATA 폴더의 test.parquet (기본: data/processed/T_bc3h 최종)
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
from shapely.geometry import Point, shape

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from model.predict import (AGE, AREA, BRAND_MATCH, RANK_SRC, SHARE, _interp, _load, _text,  # noqa: E402
                           hidden_features, plain, survival_and_contribs)

AREAS = ROOT / "backend" / "data" / "alias_areas.geojson"
DONG_SCORES = ROOT / "model" / "area_scores.json"
OUT = ROOT / "model" / "alias_scores.json"
DATA = Path(os.environ.get("ALIAS_DATA", ROOT / "data" / "processed" / "T_bc3h 최종"))
MODEL_FILES = Path(os.environ.get("ALIAS_MODEL_FILES", DATA / "models"))
MIN_SITES = 10      # 구역은 좁아 동(5곳)보다 높게 (2026-11-15 사용자 결정)
DONG_MIN_SITES = 5  # 동 점수표 기준 (비교 대상 동 집합)


def model_dir():
    """model/ 의 설정 파일 + 모델 파일을 한 폴더로 (모델 파일은 git 밖이라 위치가 다를 수 있다)."""
    spec = json.loads((ROOT / "model" / "features.json").read_text(encoding="utf-8"))
    tmp = Path(tempfile.mkdtemp(prefix="alias_model_"))
    for name in ("features.json", "score_ref.json"):
        shutil.copy(ROOT / "model" / name, tmp / name)
    for name in spec["model_files"]:
        src = ROOT / "model" / name if (ROOT / "model" / name).exists() else MODEL_FILES / name
        if not src.exists():
            sys.exit(f"모델 파일 없음: {name} (model/ 또는 {MODEL_FILES})")
        shutil.copy(src, tmp / name)
    return tmp


# ---------- 1. 자리별 예측 (notebooks/11_area_scores.ipynb 1·3번 셀과 같은 코드) ----------
spec, ref, boosters = _load(model_dir())
FEATURES, CATS = spec["features"], spec["categories"]
HIDE = {"프랜차이즈여부", AREA} | set(spec.get("brand_features", []))

raw = pd.read_parquet(DATA / "test.parquet")
for c in ["구", "업종"]:
    raw[c] = raw[c].astype(str)
site = raw.copy()
for c in spec["percentile_features"]:
    site[c] = site[c].rank(pct=True)
site[AGE] = spec["service_defaults"][AGE]
site[AREA] = site["업종"].map(spec["service_defaults"]["인허가_시설면적_업종중앙값"]).astype(float)
if SHARE in FEATURES:
    site[SHARE] = site["반경300m_동종업종수"] / site["반경300m_전체점포수"].replace(0, np.nan)
for d in spec.get("derived", {}).get("rank_features", {}):
    by_ind = spec["derived"]["rank_ref"]["by_feature"][d]
    site[d] = [_interp(v, by_ind[i]) if pd.notna(v) else np.nan for v, i in zip(site[RANK_SRC[d]], site["업종"])]
if spec.get("brand_features"):
    site[BRAND_MATCH] = 0
    site[[f for f in spec["brand_features"] if f != BRAND_MATCH]] = np.nan
if "면적_대_업종중앙값" in FEATURES:
    site["면적_대_업종중앙값"] = site[AREA] / raw.groupby("업종")[AREA].transform("median")
    site["점포면적_건물비중"] = site[AREA] / np.expm1(site["건물_연면적_log"]).replace(0, np.nan)
if "건물_상태" in site.columns:
    site = site[site["건물_상태"] == "정상"]


def frame(df):
    X = df[FEATURES].copy()
    for c in spec["categorical"]:
        X[c] = pd.Categorical(X[c], categories=CATS[c])
    return X


probs, contribs, dong_medians = {}, {}, {}
for fr in (0, 1):
    p, contribs[fr] = survival_and_contribs(frame(site.assign(프랜차이즈여부=fr)), spec, boosters)
    probs[fr] = pd.Series(p, index=site.index)
    g = site.assign(p=probs[fr]).groupby(["구", "행정동명", "업종"])["p"].agg(["median", "size"]).reset_index()
    dong_medians[fr] = g[g["size"] >= DONG_MIN_SITES]

# ---------- 검증: 같은 코드로 다시 낸 동 점수 == model/area_scores.json ----------
saved = {(r["행정동"], r["업종"], r["프랜차이즈"]): r["score"]
         for r in json.loads(DONG_SCORES.read_text(encoding="utf-8"))["rows"]}
diffs = []
for fr in (0, 1):
    g = dong_medians[fr].copy()
    g["score"] = g.groupby("업종")["median"].rank(pct=True) * 100
    diffs += [abs(round(s, 1) - saved[(d, i, bool(fr))]) for d, i, s in zip(g["행정동명"], g["업종"], g["score"])
              if (d, i, bool(fr)) in saved]
print(f"검증: 동 점수 {len(diffs)}행 재계산, area_scores.json 과 최대 차이 {max(diffs):.2f}점 (행 수 {len(saved)})")
assert len(diffs) == len(saved) and max(diffs) < 0.11, "동 점수표와 다르다 — 모델·데이터 버전 확인"

# ---------- 2~5. 구역 점수 ----------
areas = json.loads(AREAS.read_text(encoding="utf-8"))["features"]
xy = list(zip(pd.to_numeric(site["경도"], errors="coerce"), pd.to_numeric(site["위도"], errors="coerce")))


def reasons(fr, idx, ind, k=3):
    mean_c = contribs[fr].loc[idx].mean()
    vals = {"구": raw.loc[idx[0], "구"], "업종": ind} | {f: raw.loc[idx, f].median() for f in mean_c.index
                                                       if f not in spec["categorical"]}
    hide = (HIDE | hidden_features(spec, vals)) & set(mean_c.index)
    s = mean_c.drop(sorted(hide))
    vref = ref["value_by_industry"][ind]
    fmt = lambda ser: [{"feature": f, "value": plain(vals[f]), "shap": round(float(v), 3),
                        "text": _text(f, vals[f], ind, vref)} for f, v in ser.items()]
    return fmt(s[s > 0].sort_values(ascending=False).head(k)), fmt(s[s < 0].sort_values().head(k))


rows, summary = [], []
for f in areas:
    a = f["properties"]
    poly = shape(f["geometry"])
    inside = site[[x == x and poly.contains(Point(x, y)) for x, y in xy]]  # x == x: 좌표 결측 제외
    for ind, grp in inside.groupby("업종"):
        if len(grp) < MIN_SITES:
            continue
        for fr in (0, 1):
            med = float(probs[fr].loc[grp.index].median())
            ref_meds = dong_medians[fr].loc[dong_medians[fr]["업종"] == ind, "median"]
            score = float((ref_meds <= med).mean() * 100)
            pos, neg = reasons(fr, grp.index, ind)
            rows.append({"구역": a["name"], "별칭": a["aliases"], "행정동": a["dongs"], "업종": ind, "프랜차이즈": bool(fr),
                         "score": round(score, 1), "sites": int(len(grp)),
                         "positive_factors": [x["text"] for x in pos], "negative_factors": [x["text"] for x in neg],
                         "positive": pos, "negative": neg})
    summary.append((a["name"], len(inside), sorted(i for i, g in inside.groupby("업종") if len(g) >= MIN_SITES)))

v = spec["model_version"]
OUT.write_text(json.dumps({
    "model_version": v,
    "how": f"2024-12 점포 자리별 {v} 예측(영업연수 0, 면적 업종 중앙값, 브랜드 미입력) → 별칭 구역(backend/data/alias_areas.geojson) 안 "
           f"(구역, 업종) 중앙값 → 같은 업종·같은 프랜차이즈 설정의 동 중앙값(자리 {DONG_MIN_SITES}곳 이상 동) 중 구역 중앙값 이하 비율 × 100 "
           f"(동 점수와 같은 잣대). 구역 안 자리 {MIN_SITES}곳 미만 업종은 행 없음 → 동 점수로 대신 답한다. 요인 = 구역 자리 SHAP 평균 상위 3개. "
           "모델이 바뀌면 scripts/build_alias_scores.py 를 다시 실행한다",
    "min_sites": MIN_SITES,
    "rows": rows,
}, ensure_ascii=False, indent=1), encoding="utf-8")

print(f"{len(rows)}행 저장 → {OUT.relative_to(ROOT)}")
for name, n, inds in summary:
    print(f"  {name}: 자리 {n}곳, 점수 있는 업종 {len(inds)}개 {inds[:8]}{' …' if len(inds) > 8 else ''}")
