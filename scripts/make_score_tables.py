"""새 공식 동·골목 점수표 (전체 연도 모델 T_bc3h_all, 2026-11-26).

점수 공식 (상철 제안, scripts/validate_dong_score.py 로 실제 폐업률 검증 — val·test 모두 등급이 실제 폐업률을 순서대로 나눔)
  동 평균   = 2024-12 같은 업종 가게 자리(건물 확인)를 '새로 여는 가게'로 예측한 폐업 확률의 평균
  업종 평균 = 같은 도시·업종·프랜차이즈 설정의 자리 전체 평균
  폐업위험  = (자리 수 × 동 평균 + K × 업종 평균) ÷ (자리 수 + K), K = 20 (val로 0~100 비교, 차이 0.004 이내)
  배수      = 폐업위험 ÷ 업종 평균
  등급      = 배수 < 0.8 매우 낮음, < 0.95 낮음, < 1.05 보통, < 1.2 높음, 그 이상 매우 높음
  참고용    = 자리 20곳 미만. 5곳 미만 동은 행을 만들지 않는다 (데이터 부족)
  score     = 호환용 0~100. 같은 도시·업종·설정 안에서 폐업위험이 낮은 순위 (화면을 배수·등급으로 바꾸기 전까지 서비스용)

골목 구역(backend/data/alias_areas.geojson, 부산): 구역 안 자리로 같은 공식. 자리 10곳 미만 업종은 행 없음 (기존 기준)
  score(호환용) = 같은 업종·설정의 동 폐업위험 중 구역보다 위험하거나 같은 동의 비율 × 100 (동 점수와 같은 잣대)
생활인구: data/interim/all_years/bc3h_all_years_livepop.parquet 의 2024년 값 (거주+근무+방문 합, 동마다 하나).
  수준 = 도시 안 동 3등분 (적음·보통·많음). 점수에는 섞지 않는다

출력: model/t_bc3h_all/{busan,seoul}/(features.json, score_ref.json, area_scores.json), model/t_bc3h_all/alias_scores.json
  features.json·score_ref.json 은 T_bc3h_seoul 기준표(같은 2024-12 스냅샷)에 모델만 바꾼 것 (predict() 용)
서빙 파일(model/area_scores.json 등)은 건드리지 않는다

실행: .venv/bin/python -u scripts/make_score_tables.py
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from shapely.geometry import Point, shape

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from model.predict import (AGE, AREA, BRAND_MATCH, RANK_SRC, SHARE, _interp, _load, _text,  # noqa: E402
                           hidden_features, plain, survival_and_contribs)

VERSIONS = ROOT / "data" / "processed" / "versions"
CITY_FILES = {"부산": ("busan", VERSIONS / "T_bc3h", ""), "서울": ("seoul", VERSIONS / "T_bc3h_seoul", "seoul_")}
BASE = ROOT / "model" / "t_bc3h_seoul"  # 기준표(2024-12 스냅샷) 출처
OUT = ROOT / "model" / "t_bc3h_all"
LIVEPOP = ROOT / "data" / "interim" / "all_years" / "bc3h_all_years_livepop.parquet"
AREAS = ROOT / "backend" / "data" / "alias_areas.geojson"
K = 20
MIN_SITES, REF_SITES, ALIAS_MIN_SITES = 5, 20, 10
GRADES = [(0.8, "매우 낮음"), (0.95, "낮음"), (1.05, "보통"), (1.2, "높음"), (np.inf, "매우 높음")]
KEY = ["구", "행정동명", "업종"]
HOW = (f"2024-12 같은 업종 자리별 T_bc3h_all(관측 2020~2024 학습) 예측 폐업 확률(영업연수 0, 면적 업종 중앙값, 브랜드 미입력). "
       f"폐업위험 = (자리 수 × 동 평균 + {K} × 업종 평균) ÷ (자리 수 + {K}), 배수 = 폐업위험 ÷ 업종 평균, "
       "등급 경계 0.8/0.95/1.05/1.2. 자리 20곳 미만 참고용, 5곳 미만 제외. score 는 호환용 순위(0~100, 높을수록 안전). "
       "요인 = 자리별 SHAP 평균 상위 3개 (값은 중앙값). 생활인구는 2024년 값, 점수에 섞지 않음")


def grade(ratio):
    return next(name for bound, name in GRADES if ratio < bound)


def write_spec(city, folder_name):
    """T_bc3h_seoul 기준표에 모델만 T_bc3h_all 로 바꿔 저장"""
    info = json.loads((OUT / "train_info.json").read_text(encoding="utf-8"))
    spec = json.loads((BASE / folder_name / "features.json").read_text(encoding="utf-8"))
    spec.update({"model_version": "T_bc3h_all", "model_files": [f"../{f}" for f in info["model_files"]],
                 "data_version": "T_bc3h_all", "train": {**spec["train"], **info["train"]},
                 "origin": f"scripts/train_all_years.py 모델 + T_bc3h_seoul {city} 기준표(2024-12 스냅샷)",
                 "val_auc_2023": None, "performance": info["performance"]})
    d = OUT / folder_name
    d.mkdir(parents=True, exist_ok=True)
    (d / "features.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1, allow_nan=False), encoding="utf-8")
    ref = json.loads((BASE / folder_name / "score_ref.json").read_text(encoding="utf-8"))
    ref["source"] = "호환용 (T_bc3h_seoul val 예측 분포). 새 공식에서는 배수·등급을 쓴다"
    (d / "score_ref.json").write_text(json.dumps(ref, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    return _load(d)


def prepare_sites(raw, spec):
    """make_bc3h_seoul_serving.build_area_scores 와 같은 '새로 여는 가게' 자리 (건물 확인)"""
    site = raw.copy()
    for c in spec["percentile_features"]:
        site[c] = site[c].rank(pct=True)
    site[AGE] = 0
    site[AREA] = site["업종"].map(spec["service_defaults"]["인허가_시설면적_업종중앙값"]).astype(float)
    site[SHARE] = site["반경300m_동종업종수"] / site["반경300m_전체점포수"].replace(0, np.nan)
    for d in spec["derived"]["rank_features"]:
        by_ind = spec["derived"]["rank_ref"]["by_feature"][d]
        site[d] = [_interp(v, by_ind[i]) if pd.notna(v) else np.nan for v, i in zip(site[RANK_SRC[d]], site["업종"])]
    site[BRAND_MATCH] = 0
    site[[f for f in spec["brand_features"] if f != BRAND_MATCH]] = np.nan
    site["면적_대_업종중앙값"] = site[AREA] / raw.groupby("업종")[AREA].transform("median")
    site["점포면적_건물비중"] = site[AREA] / np.expm1(site["건물_연면적_log"]).replace(0, np.nan)
    return site[site["건물_상태"] == "정상"]


def frame(df, spec):
    X = df[spec["features"]].copy()
    for c in spec["categorical"]:
        X[c] = pd.Categorical(X[c].astype(str), categories=spec["categories"][c])
    return X


def livepop_levels():
    d = pd.read_parquet(LIVEPOP, columns=["도시", "연도", "구", "행정동명", "생활인구_일평균_log"])
    d = d[d["연도"] == 2024].groupby(["도시", "구", "행정동명"])["생활인구_일평균_log"].first().dropna().reset_index()
    d["생활인구_일평균"] = np.expm1(d["생활인구_일평균_log"]).round().astype(int)
    d["생활인구_수준"] = d.groupby("도시")["생활인구_일평균_log"].transform(
        lambda s: pd.cut(s.rank(pct=True), [0, 1 / 3, 2 / 3, 1], labels=["적음", "보통", "많음"]).astype(str))
    return {(r.도시, r.구, r.행정동명): (int(r.생활인구_일평균), r.생활인구_수준) for r in d.itertuples()}


class Scorer:
    """한 도시: 자리별 예측·SHAP을 한 번 계산해 두고 동·골목 점수에 같이 쓴다"""

    def __init__(self, city, spec, ref, boosters, raw):
        self.city, self.spec, self.ref, self.raw = city, spec, ref, raw
        self.site = prepare_sites(raw, spec)
        self.p, self.contrib, self.ind_mean = {}, {}, {}
        for fr in (0, 1):
            p_surv, self.contrib[fr] = survival_and_contribs(frame(self.site.assign(프랜차이즈여부=fr), spec), spec, boosters)
            self.p[fr] = pd.Series(1 - p_surv, index=self.site.index)  # 폐업 확률
            self.ind_mean[fr] = self.p[fr].groupby(self.site["업종"]).mean()
        self.hide_base = {"프랜차이즈여부", AREA} | set(spec["brand_features"])

    def risk(self, idx, ind, fr):
        n, m, im = len(idx), float(self.p[fr].loc[idx].mean()), float(self.ind_mean[fr][ind])
        shrunk = (n * m + K * im) / (n + K)
        return {"폐업위험": round(shrunk, 4), "업종평균": round(im, 4), "배수": round(shrunk / im, 3),
                "등급": grade(shrunk / im), "sites": n, "참고용": n < REF_SITES}

    def reasons(self, idx, ind, fr, gu, k=3):
        mean_c = self.contrib[fr].loc[idx].mean()
        vals = {"구": gu, "업종": ind} | {f: self.raw.loc[idx, f].median() for f in mean_c.index
                                        if f not in self.spec["categorical"]}
        hide = (self.hide_base | hidden_features(self.spec, vals)) & set(mean_c.index)
        s = mean_c.drop(sorted(hide))
        vref = self.ref["value_by_industry"][ind]
        fmt = lambda ser: [{"feature": f, "value": plain(vals[f]), "shap": round(float(v), 3),
                            "text": _text(f, vals[f], ind, vref)} for f, v in ser.items()]
        pos, neg = fmt(s[s > 0].sort_values(ascending=False).head(k)), fmt(s[s < 0].sort_values().head(k))
        return {"positive_factors": [x["text"] for x in pos], "negative_factors": [x["text"] for x in neg],
                "positive": pos, "negative": neg}

    def dong_rows(self, livepop):
        rows = []
        for (gu, dong, ind), idx in self.site.groupby(KEY).groups.items():
            if len(idx) < MIN_SITES:
                continue
            lp = livepop.get((self.city, gu, dong), (None, None))
            for fr in (0, 1):
                rows.append({"city": self.city, "구": gu.removeprefix(f"{self.city} "), "행정동": dong, "업종": ind,
                             "프랜차이즈": bool(fr), **self.risk(idx, ind, fr),
                             "생활인구_일평균": lp[0], "생활인구_수준": lp[1], **self.reasons(idx, ind, fr, gu)})
        t = pd.DataFrame(rows)
        t["score"] = (t.groupby(["업종", "프랜차이즈"])["폐업위험"].rank(pct=True, ascending=False) * 100).round(1)
        return t

    def alias_rows(self, dongs):
        areas = json.loads(AREAS.read_text(encoding="utf-8"))["features"]
        xy = list(zip(pd.to_numeric(self.site["경도"], errors="coerce"), pd.to_numeric(self.site["위도"], errors="coerce")))
        rows = []
        for f in areas:
            a, poly = f["properties"], shape(f["geometry"])
            inside = self.site[[x == x and poly.contains(Point(x, y)) for x, y in xy]]  # x == x: 좌표 결측 제외
            for ind, grp in inside.groupby("업종"):
                if len(grp) < ALIAS_MIN_SITES:
                    continue
                for fr in (0, 1):
                    r = self.risk(grp.index, ind, fr)
                    ref_risk = dongs.loc[(dongs["업종"] == ind) & (dongs["프랜차이즈"] == bool(fr)), "폐업위험"]
                    rows.append({"구역": a["name"], "별칭": a["aliases"], "행정동": a["dongs"], "업종": ind,
                                 "프랜차이즈": bool(fr), "score": round(float((ref_risk >= r["폐업위험"]).mean() * 100), 1),
                                 **r, **self.reasons(grp.index, ind, fr, a["gu"])})
        return rows


def main():
    livepop = livepop_levels()
    alias = None
    for city, (folder_name, folder, pre) in CITY_FILES.items():
        print(f"[{city}]")
        spec, ref, boosters = write_spec(city, folder_name)
        raw = pd.read_parquet(folder / f"{pre}test.parquet")  # 관측 2024-12 스냅샷 (라벨은 쓰지 않는다)
        for c in ["구", "업종"]:
            raw[c] = raw[c].astype(str)
        sc = Scorer(city, spec, ref, boosters, raw)
        dongs = sc.dong_rows(livepop)
        rows = json.loads(dongs.to_json(orient="records", force_ascii=False))
        (OUT / folder_name / "area_scores.json").write_text(json.dumps(
            {"model_version": "T_bc3h_all", "city": city, "how": HOW, "rows": rows}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        g = dongs[~dongs["프랜차이즈"]]
        print(f"  동 점수 {len(dongs):,}행, 개인 등급 {g['등급'].value_counts().to_dict()}, 참고용 {g['참고용'].mean():.0%}, "
              f"생활인구 없는 동 {g['생활인구_수준'].isna().sum()}행")
        if city == "부산":
            alias = sc.alias_rows(dongs)
    (OUT / "alias_scores.json").write_text(json.dumps(
        {"model_version": "T_bc3h_all", "how": HOW + f". 골목 구역은 자리 {ALIAS_MIN_SITES}곳 미만 업종 행 없음",
         "min_sites": ALIAS_MIN_SITES, "rows": alias}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"골목 점수 {len(alias)}행 → {(OUT / 'alias_scores.json').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
