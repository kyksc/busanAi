"""서울 4업종 점포를 서울 인허가와 연결하고 연결률, 영업연수, 스냅샷 라벨과 인허가 폐업신고의 일치율을 본다.
실행: CITY=서울 python seoul_license_match.py   (build_labels.py를 서울 모드로 먼저 돌려 둘 것)
입력: data/processed_seoul/sangga_labeled_*.csv, data/raw/license_seoul/{파일}.csv (cp949, 일부 바이트 깨짐)
출력: data/interim_seoul/sangga_4industries_license_{T}_{비교}.csv
매칭 규칙은 license_features.py와 같다 (T 시점 영업 중, 반경 40m, 상호 유사도 0.6 또는 접두어).
"""
import csv
import os
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree

os.environ.setdefault("CITY", "서울")
CITY = os.environ["CITY"]
_SUF = ("" if CITY == "부산" else "_seoul") + ("_q" if os.environ.get("QUARTERLY") else "")
from build_labels import PAIRS, normalize_name, to_xy  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
IN_DIR = ROOT / "data" / ("processed" + _SUF)
OUT_DIR = ROOT / "data" / ("interim" + _SUF)
LIC_DIR = ROOT / "data" / "raw" / ("license" if CITY == "부산" else "license_seoul")
OUT_DIR.mkdir(parents=True, exist_ok=True)
TARGET = {"카페", "편의점", "미용실", "치킨"}
FOOD = ["식품_휴게음식점", "식품_일반음식점"]
SOURCES = {"카페": FOOD, "치킨": FOOD, "미용실": ["생활_미용업"], "편의점": ["기타_담배소매업", "식품_휴게음식점"]}
_tm = Transformer.from_crs("EPSG:5174", "EPSG:5179", always_xy=True)


def load_license(name):
    d = pd.read_csv(LIC_DIR / f"{name}.csv", dtype=str, encoding="cp949", encoding_errors="replace", low_memory=False)
    d = d[d["좌표정보(X)"].fillna("").str.strip() != ""].copy()
    d["x"], d["y"] = _tm.transform(pd.to_numeric(d["좌표정보(X)"], errors="coerce").values, pd.to_numeric(d["좌표정보(Y)"], errors="coerce").values)
    d = d[np.isfinite(d.x) & np.isfinite(d.y)].copy()
    d["norm"] = d["사업장명"].fillna("").map(normalize_name)
    d["open"] = pd.to_datetime(d["인허가일자"], errors="coerce")
    d["close"] = pd.to_datetime(d["폐업일자"], errors="coerce")
    area_col = next((c for c in ("시설총규모", "소재지면적") if c in d), None)
    d["area"] = pd.to_numeric(d[area_col], errors="coerce") if area_col else np.nan
    d["kind"] = d["업태구분명"].fillna("") if "업태구분명" in d else ""
    d["source"] = name
    return d[["x", "y", "norm", "open", "close", "area", "kind", "source"]].reset_index(drop=True)


def same_name(a, b):
    return bool(a and b) and (SequenceMatcher(None, a, b).ratio() >= 0.6 or a.startswith(b) or b.startswith(a))


def main():
    lics = {n: load_license(n) for n in {s for v in SOURCES.values() for s in v}}
    print({n: len(d) for n, d in lics.items()})
    licenses = {ind: pd.concat([lics[s] for s in srcs], ignore_index=True) for ind, srcs in SOURCES.items()}
    for base, comp in PAIRS:
        t = pd.Timestamp(f"{base[:4]}-{base[4:]}-01") + pd.offsets.MonthEnd(0)
        t_end = pd.Timestamp(f"{comp[:4]}-{comp[4:]}-01") + pd.offsets.MonthEnd(0)
        with open(IN_DIR / f"sangga_labeled_{base}_{comp}.csv", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            fields = reader.fieldnames
            rows = [r for r in reader if r["상권업종소분류명"] in TARGET]
        new = ["인허가_매칭", "인허가_영업연수", "인허가_시설면적", "인허가_업태", "인허가_폐업신고"]
        print(f"\n[{base} -> {comp}] 4업종 {len(rows):,}건")
        for r in rows:
            r.update({c: "" for c in new})
        for ind, lic_all in licenses.items():
            lic = lic_all[(lic_all.open <= t) & (lic_all.close.isna() | (lic_all.close > t))].reset_index(drop=True)
            tree = cKDTree(lic[["x", "y"]].values)
            tg = [r for r in rows if r["상권업종소분류명"] == ind]
            pts = to_xy(tg)
            m = agree = both_closed = 0
            snap_closed = lic_closed = 0
            for row, p, cands in zip(tg, pts, tree.query_ball_point(pts, 40)):
                name = normalize_name(row["상호명"])
                best = None
                for j in cands:
                    if same_name(name, lic.norm[j]):
                        dist = float(np.hypot(*(p - (lic.x[j], lic.y[j]))))
                        if best is None or dist < best[1]:
                            best = (j, dist)
                if best is None:
                    row["인허가_매칭"] = 0
                    continue
                j = best[0]
                m += 1
                row["인허가_매칭"] = 1
                row["인허가_영업연수"] = f"{(t - lic.open[j]).days / 365.25:.2f}"
                row["인허가_시설면적"] = "" if pd.isna(lic.area[j]) or lic.area[j] <= 0 else f"{lic.area[j]:g}"
                row["인허가_업태"] = lic.kind[j]
                lc = int(pd.notna(lic.close[j]) and lic.close[j] <= t_end)  # 인허가상 비교시점까지 폐업 신고
                row["인허가_폐업신고"] = lc
                sc = 1 - int(row["survived"])
                agree += lc == sc
                snap_closed += sc
                lic_closed += lc
            print(f"  {ind}: {len(tg):,}개 중 연결 {m:,} ({m / max(len(tg), 1):.0%}), 연결 점포 라벨 일치 {agree / max(m, 1):.1%} "
                  f"(스냅샷 폐업 {snap_closed:,} / 인허가 폐업 {lic_closed:,})")
        out = OUT_DIR / f"sangga_4industries_license_{base}_{comp}.csv"
        with open(out, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields + new)
            w.writeheader()
            w.writerows(rows)
        print(f"  -> {out}", flush=True)


if __name__ == "__main__":
    main()
