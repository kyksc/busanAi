"""브랜드 스냅샷 공백으로 생긴 가짜 폐업 라벨을 생존으로 바로잡는다 (원본 parquet은 건드리지 않고 새 폴더에 저장).

배경: 상가정보의 어떤 스냅샷에서 한 체인의 점포가 통째로 빠졌다가 다음 스냅샷에 다시 나타나는 경우가 있다.
  맥도날드 2023-12 4곳 (앞뒤 분기 43곳), 2025-12 3곳 (다음 분기 92곳), 버거킹 2024-12 6곳 (앞 30곳, 뒤 35곳).
기존 보정(ID재등록, 발행공백, 지연재등록)은 같은 번호나 비슷한 이름·주소가 필요한데, 이 경우는 이름("한국맥도날드…")과
업종 분류(버거 -> 피자)가 바뀌고 번호도 달라서 놓쳤다. 그 결과 학습·시험 라벨에 실제로 영업 중인 매장이 폐업으로 들어갔다.

규칙 (모두 만족해야 생존으로 바꾼다):
  1. 점포 상호가 브랜드(공정위 브랜드 이름 또는 ALIAS)로 시작하거나 ALIAS를 포함한다.
  2. 그 브랜드의 점포 수가 비교 시점(생존판정시점) 스냅샷에서 앞 3개·뒤 3개 스냅샷 각각의 최대값 중 작은 쪽의 절반 미만이다 (15곳 이상). = 스냅샷 공백
  3. 비교 시점 이후 12개월 안의 스냅샷 중, 그 브랜드가 공백이 아닌 스냅샷에서 30m 안에 같은 브랜드 점포가 있다.
공백이 아닌 평범한 체인 폐업(편의점이 나가고 옆에 새로 열린 경우 등)은 건드리지 않는다.

출력: --out 폴더에 같은 이름의 parquet (survived 수정, 라벨보정='브랜드공백재등록', 생존_원본 열 추가)와 flips.csv(바뀐 점포 목록)
실행: python brand_label_fix.py --src C:/busanAi-ext/data/processed --out C:/busanAi-ext/data/processed_fix
시험(test) 구간도 라벨만 고친다. 이 스크립트는 모델을 돌리지 않는다.
"""
import argparse
import glob
import pickle
import re
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from reclass_chains import STOP, norm

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
ALIAS = {"맥도날드": "맥도날드", "버거킹": "버거킹"}  # 이름 안 어디에 있어도 (한국맥도날드, 비케이알버거킹, 이지케이버거킹)
MIN_BRAND = 15       # 공백 판정에 필요한 앞뒤 스냅샷 점포 수
WINDOW = 3           # 앞뒤로 정상 시점을 찾는 스냅샷 수
GAP_RATIO = 0.5
RADIUS_M = 30.0
SPLITS = ["train_2020", "train_2021", "train", "val", "test"]


def load_ftc_pattern():
    fr = []
    for f in sorted(glob.glob(str(RAW / "ftc_brands_20*.csv"))):
        fr.append(pd.read_csv(f, dtype=str, encoding="utf-8-sig")[["jngBizCrtraYr", "brandNm"]])
    b = pd.concat(fr).sort_values("jngBizCrtraYr").drop_duplicates("brandNm", keep="last")
    names = {norm(n) for n in b["brandNm"]}
    names = {n for n in names if len(n) >= 3 and n not in STOP}
    return re.compile(r"^(?:한국|주식회사)?(" + "|".join(re.escape(k) for k in sorted(names, key=len, reverse=True)) + ")")


def brand_key(name_norm, pat):
    for alias, k in ALIAS.items():
        if alias in name_norm:
            return k
    m = pat.match(name_norm)
    return m.group(1) if m else None


def xy(lon, lat):
    return np.column_stack([np.asarray(lon, float) * np.cos(np.radians(35.1)) * 111320.0, np.asarray(lat, float) * 110574.0])


def add12(period):
    return str(int(period) + 100)


def load_snapshots(pat):
    """분기 스냅샷마다 브랜드 키가 있는 점포만 남긴다 (좌표 포함)."""
    out = {}
    for f in sorted(glob.glob(str(RAW / "상가(상권)정보_부산_20*.csv"))):
        p = re.search(r"_(\d{6})\.csv$", f).group(1)
        d = pd.read_csv(f, dtype=str, encoding="utf-8-sig", low_memory=False, usecols=["상호명", "경도", "위도"])
        names = d["상호명"].fillna("")
        uniq = pd.Series(names.unique())
        kmap = dict(zip(uniq, uniq.map(lambda s: brand_key(norm(s), pat))))
        d["key"] = names.map(kmap)
        d = d[d["key"].notna()].copy()
        d["경도"], d["위도"] = d["경도"].astype(float), d["위도"].astype(float)
        out[p] = d[["key", "경도", "위도"]]
    return out


def find_gaps(snaps):
    """(브랜드, 스냅샷) -> 공백 여부. 앞 3개와 뒤 3개 스냅샷 중 각각 한 번은 MIN_BRAND곳 이상 있었는데(작은 쪽 기준),
    이 스냅샷이 그 절반 미만이면 공백. 맥도날드는 2025년에 75, 1, 2, 3, 92곳처럼 번갈아 비어서 바로 앞뒤 한 칸만 보면 못 잡는다.
    한 번 줄고 계속 낮으면(수준 변화) 뒤쪽에 정상 시점이 없어 공백으로 보지 않는다."""
    periods = sorted(snaps)
    counts = pd.DataFrame({p: snaps[p]["key"].value_counts() for p in periods}).fillna(0).astype(int)
    gaps = set()
    for i in range(1, len(periods) - 1):
        prev = counts[periods[max(0, i - WINDOW):i]].max(axis=1)
        nxt = counts[periods[i + 1:i + 1 + WINDOW]].max(axis=1)
        lo = np.minimum(prev, nxt)
        bad = counts.index[(lo >= MIN_BRAND) & (counts[periods[i]] < GAP_RATIO * lo)]
        gaps.update((k, periods[i]) for k in bad)
    return gaps, counts


def fix_split(df, snaps, gaps, pat):
    c_period = df["생존판정시점"].iloc[0]
    later = [p for p in sorted(snaps) if c_period < p <= add12(c_period)]
    names = df["상호명"].fillna("")
    uniq = pd.Series(names.unique())
    kmap = dict(zip(uniq, uniq.map(lambda s: brand_key(norm(s), pat))))
    df = df.copy()
    df["_key"] = names.map(kmap)
    cand = df[(df["survived"] == 0) & df["_key"].notna()]
    cand = cand[[(k, c_period) in gaps for k in cand["_key"]]]
    flips = []
    for k, g in cand.groupby("_key"):
        pts = [snaps[p][snaps[p]["key"] == k][["경도", "위도"]].assign(p=p) for p in later if (k, p) not in gaps]
        if not pts:
            continue
        a = pd.concat(pts)
        if a.empty:
            continue
        dist, idx = cKDTree(xy(a["경도"], a["위도"])).query(xy(g["경도"], g["위도"]))
        hit = dist <= RADIUS_M
        for i, h, p in zip(g.index[hit], dist[hit], a["p"].to_numpy()[idx[hit]]):
            flips.append((i, h, p))
    for i, h, p in flips:
        df.loc[i, ["survived", "라벨보정"]] = [1, "브랜드공백재등록"]
    log = pd.DataFrame([dict(상가업소번호=df.loc[i, "상가업소번호"], 상호명=df.loc[i, "상호명"], 업종=str(df.loc[i, "업종"]), 브랜드=df.loc[i, "_key"],
                             관측시점=df.loc[i, "관측시점"], 거리m=round(h, 1), 확인스냅샷=p) for i, h, p in flips])
    return df.drop(columns="_key"), log, len(cand)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="C:/busanAi-ext/data/processed")
    ap.add_argument("--out", default="C:/busanAi-ext/data/processed_fix")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pat = load_ftc_pattern()
    cache = out / "_snaps.pkl"  # 스냅샷 27개를 읽는 데 3분쯤 걸려서 캐시한다. 원본 상가정보가 바뀌면 지운다
    if cache.exists():
        snaps = pickle.load(open(cache, "rb"))
    else:
        snaps = load_snapshots(pat)
        pickle.dump(snaps, open(cache, "wb"))
    gaps, counts = find_gaps(snaps)
    print("스냅샷 공백 (브랜드, 시점):", sorted(gaps))
    logs = []
    for s in SPLITS:
        df = pd.read_parquet(Path(a.src) / f"{s}.parquet")
        df["생존_원본"] = df["survived"]
        fixed, log, n_cand = fix_split(df, snaps, gaps, pat)
        fixed.to_parquet(out / f"{s}.parquet", index=False)
        log["split"] = s
        logs.append(log)
        print(f"{s}: 공백 브랜드의 폐업 라벨 {n_cand}곳 중 생존으로 {len(log)}곳 수정")
    flips = pd.concat(logs, ignore_index=True)
    flips.to_csv(out / "flips.csv", index=False, encoding="utf-8-sig")
    print(flips.groupby(["split", "업종", "브랜드"]).size().rename("수정").reset_index().to_string(index=False))


if __name__ == "__main__":
    main()
