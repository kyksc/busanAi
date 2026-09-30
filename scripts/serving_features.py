"""
서비스용 피처 계산: (동 또는 좌표, 업종) -> 학습 parquet과 같은 이름·정의의 피처 dict.
백엔드 /predict가 모델에 넣을 입력을 만드는 데 쓴다 (PRD 6장, 11.2).

기준 시점 T는 가장 최근 스냅샷(기본 202512). 학습 때와 같은 함수를 재사용한다:
  경쟁      T 스냅샷 반경 300m, 중복 등록은 한 가게로 (spatial_features와 같은 규칙)
  접근성    최근접역거리, 역이용객수(T 연도 실적이 없으면 가장 최근 연도), 대로변여부
  인구      T 연도 12월 통계(없으면 가장 최근 연도), 동 이름이 바뀐 경우 DONG_FALLBACK
  추세      T-1 -> T 동/업종 점포 증감률
  인허가    서비스 입력은 "새로 열 가게"이므로 인허가_영업연수 = 0, 인허가_매칭 = 1,
            인허가_시설면적 = 입력값 또는 None(결측)

동 단위 입력(PRD 11.2 B안): dong_grid()로 동 안의 100m 격자 중심점을 만들고, 각 점의 피처를
계산해 모델 예측의 중앙값을 쓴다. 행정동 경계 파일이 없어 "그 동에 등록된 점포가 1개 이상 있는
격자"를 동 영역으로 본다. 점포가 없는 빈 땅은 빠진다.

대로변여부는 점 위치에 주소가 없어, 가장 가까운 점포(50m 이내)의 도로명주소로 판정한다.

주의 - 서비스 기준 시점: 202512 원본도 앞뒤 분기(161,440 / 159,689)보다 약 4% 적다 (발행 공백).
그래서 서비스의 동점포증감률·업종점포증감률은 val(2023-12)처럼 음수 쪽으로 치우친다. 모델은 이 두
피처를 연도 안 백분위로 쓰므로, 서비스도 같은 방식으로 변환해야 한다 (기준 분포는 T 스냅샷의 4업종
점포 전체). 백분위 변환은 모델 담당과 맞출 것. 202606(159,689건)은 온전하지만 T-1과 반년 간격이라
증감률의 규모가 달라 그대로 쓸 수 없다.

검증: python serving_features.py --validate   (학습 parquet과 값이 일치하는지 확인)
      test 600개 재계산 결과 불일치는 대로변여부 1건 (같은 좌표에 주소가 다른 점포가 겹친 경우)뿐이다.
사용: python serving_features.py 전포동 카페
"""
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree

import access_features as acc
import population_features as pop
import trend_features as trend
from build_labels import PREV_PERIOD, duplicate_group_ids, load_rows, to_xy

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"

INDUSTRIES = ("카페", "편의점", "미용실", "치킨")
RADIUS_M = 300
GRID_M = 100
DAERO_LOOKUP_M = 50
LATEST_PERIOD = "202512"
PREV_FOR_TREND = {**PREV_PERIOD, "202512": "202412"}

_to_5179 = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)
_to_4326 = Transformer.from_crs("EPSG:5179", "EPSG:4326", always_xy=True)


def _latest_file_period(template, period):
    """T 연도 파일이 없으면 그 이전 중 가장 최근 것의 period를 돌려준다."""
    year = int(period[:4])
    for y in range(year, 2019, -1):
        if (RAW_DIR / template.format(period=f"{y}12")).exists():
            return f"{y}12"
    raise FileNotFoundError(template)


class FeatureBuilder:
    def __init__(self, period=LATEST_PERIOD):
        self.period = period
        rows = load_rows(period)
        self.rows = rows
        self.ids = np.array([r["상가업소번호"] for r in rows])
        self.subcat = np.array([r["상권업종소분류명"] for r in rows])
        self.gid = np.array(duplicate_group_ids(rows))
        self.xy = to_xy(rows)
        self.tree = cKDTree(self.xy)
        self.id_to_idx = {sid: i for i, sid in enumerate(self.ids)}
        self.dong_of = [(r["시군구명"], r["행정동명"]) for r in rows]
        self.legal_of = [(r["시군구명"], r["법정동명"]) for r in rows]

        names, coords = acc.load_stations()
        self.station_names, self.station_tree = names, cKDTree(coords)
        self.ridership = acc.load_ridership(_latest_file_period(acc.RIDERSHIP_TEMPLATE, period))
        pop_period = _latest_file_period(pop.POP_TEMPLATE, period)
        self.population = pop.load_population(pop_period)
        self.households = pop.load_households(pop_period)

        prev = PREV_FOR_TREND[period]
        self.prev_total, self.prev_industry = trend.count_by_dong(prev)
        self.curr_total, self.curr_industry = trend.count_by_dong(period)

    # --- 동 처리 -------------------------------------------------------------------------
    def names(self):
        """입력으로 받을 수 있는 동 이름 (행정동명 + 법정동명) -> 그 이름이 있는 구 목록."""
        out = {}
        for (gu, hd), (_, ld) in zip(self.dong_of, self.legal_of):
            for n in (hd, ld):
                out.setdefault(n, set()).add(gu)
        return {n: sorted(g) for n, g in out.items()}

    def resolve_dong(self, name, gu=None):
        """동 이름(행정동 또는 법정동) -> (구, 해당 점포 인덱스). 사용자는 "전포동"(법정동)처럼 말하지만
        행정동은 "전포1동"·"전포2동"으로 나뉘므로 둘 다 찾는다. 여러 구에 같은 이름이 있으면 gu가 필요하다."""
        idx = [i for i in range(len(self.rows))
               if name in (self.dong_of[i][1], self.legal_of[i][1]) and (gu is None or self.dong_of[i][0] == gu)]
        if not idx:
            raise KeyError(f"동 '{name}'을 찾을 수 없음")
        gus = sorted({self.dong_of[i][0] for i in idx})
        if len(gus) > 1:
            raise ValueError(f"'{name}'은 여러 구에 있음: {gus}")
        return gus[0], idx

    def dong_grid(self, idx, grid_m=GRID_M):
        """그 동에 점포가 있는 100m 격자의 중심점 (위도, 경도) 목록."""
        cells = {(int(x // grid_m), int(y // grid_m)) for x, y in self.xy[idx]}
        centers = np.array([[(cx + 0.5) * grid_m, (cy + 0.5) * grid_m] for cx, cy in sorted(cells)])
        lon, lat = _to_4326.transform(centers[:, 0], centers[:, 1])
        return list(zip(lat, lon))

    def nearest_dong(self, x, y):
        return self.dong_of[int(self.tree.query([x, y])[1])]

    # --- 피처 ---------------------------------------------------------------------------
    def features_at(self, industry, lat=None, lon=None, gu=None, dong=None, franchise=False,
                    area=None, exclude_id=None):
        """한 지점의 피처 dict. exclude_id는 검증용(그 점포 자신을 이웃에서 뺀다)."""
        if industry not in INDUSTRIES:
            raise ValueError(f"지원 업종: {INDUSTRIES}")
        x, y = _to_5179.transform(lon, lat)
        if gu is None or dong is None:
            gu, dong = self.nearest_dong(x, y)

        own_gid = self.gid[self.id_to_idx[exclude_id]] if exclude_id else None
        near = [i for i in self.tree.query_ball_point([x, y], RADIUS_M) if self.gid[i] != own_gid]
        total = len({self.gid[i] for i in near})
        same = len({self.gid[i] for i in near if self.subcat[i] == industry})

        dist, si = self.station_tree.query([x, y])
        station = self.station_names[si]
        d_near, i_near = self.tree.query([x, y], k=1)
        daero = int(d_near <= DAERO_LOOKUP_M and acc.is_daero(self.rows[i_near]["도로명주소"]) == 1)

        key = (gu, dong)
        lookup = key if key in self.population else pop.DONG_FALLBACK.get(key, key)
        p, h = self.population.get(lookup), self.households.get(lookup)
        return {
            "업종": industry,
            "구": gu,
            "반경300m_동종업종수": same,
            "반경300m_전체점포수": total,
            "반경300m_밀도": same / total if total else 0.0,
            "최근접역거리": float(dist),
            "역이용객수": self.ridership.get(station),
            "대로변여부": daero,
            "동총인구": p["total"] if p else None,
            "20대비율": p["age20"] / p["total"] if p and p["total"] else None,
            "30-40대비율": p["age3040"] / p["total"] if p and p["total"] else None,
            "1인가구비율": h["single"] / h["households"] if h and h["households"] else None,
            "세대당인구": p["total"] / h["households"] if p and h and h["households"] else None,
            "동점포증감률": _rate(self.curr_total.get(dong, 0), self.prev_total.get(dong, 0)),
            "업종점포증감률": _rate(self.curr_industry.get((dong, industry), 0),
                             self.prev_industry.get((dong, industry), 0)),
            "프랜차이즈여부": int(franchise),
            "인허가_매칭": 1,
            "인허가_영업연수": 0.0,
            "인허가_시설면적": area,
        }

    def dong_features(self, industry, dong, gu=None, **kw):
        """동 안 격자 전체의 피처 DataFrame (행 = 격자점). 예측 후 중앙값·분위수를 쓴다.
        인구·추세 피처는 격자점이 속한 행정동 기준이라 법정동 하나가 여러 행정동에 걸치면 값이 섞인다."""
        gu, idx = self.resolve_dong(dong, gu)
        pts = self.dong_grid(idx)
        return pd.DataFrame([self.features_at(industry, lat, lon, **kw) for lat, lon in pts]
                            ).assign(lat=[p[0] for p in pts], lon=[p[1] for p in pts])


def _rate(curr, prev):
    return (curr - prev) / prev if prev else None


def validate(period="202412", split="test", n=600, seed=0):
    """학습 parquet의 점포 n개를 서비스 경로로 다시 계산해 값이 같은지 본다."""
    fb = FeatureBuilder(period)
    df = pd.read_parquet(ROOT / "data" / "processed" / f"{split}.parquet").sample(n, random_state=seed)
    cols = ["반경300m_동종업종수", "반경300m_전체점포수", "반경300m_밀도", "최근접역거리", "역이용객수", "대로변여부",
            "동총인구", "20대비율", "30-40대비율", "1인가구비율", "세대당인구", "동점포증감률", "업종점포증감률"]
    bad = Counter()
    for r in df.to_dict("records"):
        got = fb.features_at(r["업종"], lat=r["위도"], lon=r["경도"], gu=r["구"], dong=r["행정동명"],
                             exclude_id=r["상가업소번호"])
        for c in cols:
            a, b = r[c], got[c]
            if (pd.isna(a) and b is None) or (not pd.isna(a) and b is not None and abs(a - b) <= 0.06 + 1e-4 * abs(a)):  # 학습 parquet은 거리를 0.1m로 반올림
                continue
            bad[c] += 1
    print(f"[{split} T={period}] {n}개 점포 재계산: 불일치 " + (", ".join(f"{c} {k}" for c, k in bad.items()) or "없음"))
    return bad


if __name__ == "__main__":
    if "--validate" in sys.argv:
        validate()
    else:
        dong, industry = sys.argv[1], sys.argv[2]
        fb = FeatureBuilder()
        grid = fb.dong_features(industry, dong)
        print(f"{dong} {industry}: 격자 {len(grid)}개")
        print(grid.drop(columns=["업종", "구", "lat", "lon"]).median(numeric_only=True).round(3).to_string())
