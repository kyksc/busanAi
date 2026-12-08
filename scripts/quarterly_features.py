"""분기 스냅샷으로 만드는 '최근 변화' 피처. 관측 시점 T 이전(T 포함) 스냅샷만 쓴다.
점포 단위:
  분기_등장분기수      최근 5개 스냅샷(T-4분기 ... T) 중 이 상가업소번호가 들어 있던 횟수 (1이면 직전 분기에 처음 등록)
  분기_상호변경        T-4분기에도 있던 번호인데 정규화 상호가 달라졌으면 1, 같으면 0, T-4분기에 없으면 결측
주변(반경 300m) 단위, 같은 소분류 / 전체:
  분기_최근폐업_동종, 분기_최근폐업_전체     T-1분기에는 있었는데 T에는 없는 번호 수 (바로 직전 분기의 폐업·누락)
  분기_전분기폐업_동종, 분기_전분기폐업_전체   T-2분기에는 있었고 T-1분기에는 없는 번호 수
  분기_최근신규_동종, 분기_최근신규_전체      T에는 있는데 T-1분기에는 없는 번호 수
동·업종 단위:
  분기_동업종증감     행정동x업종 점포 수 (T / T-1분기 - 1)
한계: 같은 가게의 번호 재등록은 폐업+신규로 같이 잡힌다. 중복 등록은 따로 걸러내지 않았다.
실행: CITY=부산 QUARTERLY=1 python quarterly_features.py -> data/interim_q/qfeat_{T}.csv (부산) / interim_seoul_q (서울)
"""
import os
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree

os.environ.setdefault("QUARTERLY", "1")
from build_labels import PAIRS, PREV_PERIOD, QUARTER_FILES, normalize_name  # noqa: E402

CITY = os.environ.get("CITY", "부산")
ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / ("interim" + ("" if CITY == "부산" else "_seoul") + "_q")
RAW = ROOT / "data" / "raw"
USE = ["상가업소번호", "상호명", "상권업종소분류명", "시군구명", "행정동명", "경도", "위도"]
TARGET = ["카페", "편의점", "미용실", "치킨"]
_tr = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)
IX = {p: i for i, p in enumerate(QUARTER_FILES)}


def load(period):
    d = pd.read_csv(RAW / f"상가(상권)정보_{CITY}_{period}.csv", dtype=str, encoding="utf-8-sig", usecols=USE)
    d = d.dropna(subset=["경도", "위도"]).drop_duplicates("상가업소번호")
    d["x"], d["y"] = _tr.transform(d["경도"].astype(float).values, d["위도"].astype(float).values)
    return d.set_index("상가업소번호")


def near_counts(points, others, industries):
    """points 반경 300m 안의 others 수 (전체, 같은 소분류)."""
    if len(others) == 0:
        return np.zeros(len(points)), np.zeros(len(points))
    allc = cKDTree(others[["x", "y"]].values).query_ball_point(points[["x", "y"]].values, 300, return_length=True)
    same = np.zeros(len(points))
    for ind in TARGET:
        o = others[others["상권업종소분류명"] == ind]
        m = (industries == ind).values
        if len(o) and m.any():
            same[m] = cKDTree(o[["x", "y"]].values).query_ball_point(points.loc[m, ["x", "y"]].values, 300, return_length=True)
    return np.asarray(allc, float), same


def build(t):
    q = lambda k: QUARTER_FILES[IX[t] - k]
    snaps = {k: load(q(k)) for k in (0, 1, 2, 4)}
    s3 = load(q(3))
    cur = snaps[0]
    targets = cur[cur["상권업종소분류명"].isin(TARGET)].copy()
    ids = targets.index
    out = pd.DataFrame(index=ids)
    present = [set(snaps[k].index) for k in (0, 1, 2)] + [set(s3.index), set(snaps[4].index)]
    out["분기_등장분기수"] = [sum(i in p for p in present) for i in ids]
    prev4 = snaps[4]["상호명"].map(lambda s: normalize_name(s if isinstance(s, str) else ""))
    cur_name = targets["상호명"].map(lambda s: normalize_name(s if isinstance(s, str) else ""))
    out["분기_상호변경"] = [(np.nan if i not in prev4.index else float(prev4[i] != n)) for i, n in zip(ids, cur_name)]
    ind = targets["상권업종소분류명"]
    closed1 = snaps[1][~snaps[1].index.isin(cur.index)]
    closed2 = snaps[2][~snaps[2].index.isin(snaps[1].index)]
    opened = cur[~cur.index.isin(snaps[1].index)]
    for name, others in (("최근폐업", closed1), ("전분기폐업", closed2), ("최근신규", opened)):
        a, s = near_counts(targets, others, ind)
        out[f"분기_{name}_전체"], out[f"분기_{name}_동종"] = a, s
    cnt = lambda d: Counter(zip(d["행정동명"], d["상권업종소분류명"]))
    c0, c1 = cnt(cur), cnt(snaps[1])
    out["분기_동업종증감"] = [(c0[(h, u)] / c1[(h, u)] - 1) if c1.get((h, u)) else np.nan for h, u in zip(targets["행정동명"], ind)]
    return out


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for t, _ in PAIRS:
        o = build(t)
        o.to_csv(OUT_DIR / f"qfeat_{t}.csv", encoding="utf-8-sig")
        print(f"[T={t}] {len(o):,}개 점포, 최근폐업_동종 평균 {o['분기_최근폐업_동종'].mean():.2f}, 최근신규_동종 평균 {o['분기_최근신규_동종'].mean():.2f}, "
              f"등장분기수 분포 {o['분기_등장분기수'].value_counts().sort_index().to_dict()}", flush=True)


if __name__ == "__main__":
    main()
