"""
500m 격자 통계 피처. SGIS 격자 통계(인구·가구·사업체·종사자, 연도별)를 점포 좌표에 붙인다.

  격자_종사자       점포가 속한 500m 격자의 종사자 수 (일하는 사람 = 낮 수요 규모)
  격자_사업체수      격자의 사업체 수
  격자_인구         격자의 거주 인구
  격자_가구         격자의 가구 수
  격자_종사자_주변    3x3 격자(1.5km 사각형)의 종사자 합
  격자_인구_주변     3x3 격자의 인구 합
  격자_종사자_대_인구  종사자 / (인구 + 1)  (1보다 크면 일터 중심, 작으면 주거 중심)

시점: 관측 시점 T 연도의 격자 통계를 쓴다 (격자 통계는 연도 기준일의 값이라 T 이전 정보다).
SGIS 파일에 없는 격자는 값이 없는 곳(0명)으로 보고 0으로 채운다. 좌표가 격자 범위 밖이면 결측.
"2023년 사업체·종사자"는 파일 이름이 9023으로 잘못 붙어 있어 2023으로 읽는다.

입력: data/raw/_census_reqdoc_*/{연도}년_{가구|사업체|인구|종사자}_{구역}_500M.csv,
      data/raw/_grid_border_*/grid_{구역}_500M.shp (경계, 좌표계 EPSG:5179 = Korea 2000 통합좌표계),
      data/interim/sangga_4industries_brand_{T}_{비교}.csv
출력: data/interim/sangga_4industries_grid_{T}_{비교}.csv
"""
import glob
import struct
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer

from build_labels import PAIRS

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
INTERIM_DIR = ROOT / "data" / "interim"
ITEMS = {"인구": "to_in_001", "가구": "to_ga_001", "사업체": "to_fa_010", "종사자": "to_em_020"}
CELL = 500
TO_5179 = Transformer.from_crs("EPSG:4326", "EPSG:5179", always_xy=True)
FEATURES = ["격자_종사자", "격자_사업체수", "격자_인구", "격자_가구", "격자_종사자_주변", "격자_인구_주변", "격자_종사자_대_인구"]


def read_csv_any(path):
    for enc in ("utf-8-sig", "cp949"):
        try:
            return pd.read_csv(path, header=None, names=["연도", "격자", "항목", "값"], encoding=enc)
        except UnicodeDecodeError:
            continue
    raise ValueError(path)


def shp_boxes(shp_path):
    """shapefile에서 도형 하나하나의 바운딩박스(xmin, ymin)를 읽는다. 500m 격자는 정사각형이라 (xmin, ymin)이면 격자가 정해진다."""
    data = Path(shp_path).read_bytes()
    pos, out = 100, []
    while pos < len(data):
        rec_len = struct.unpack(">i", data[pos + 4:pos + 8])[0] * 2
        shape_type = struct.unpack("<i", data[pos + 8:pos + 12])[0]
        if shape_type != 0:
            xmin, ymin, _xmax, _ymax = struct.unpack("<4d", data[pos + 12:pos + 44])
            out.append((xmin, ymin))
        pos += 8 + rec_len
    return np.array(out)


def read_dbf_codes(dbf_path):
    """dbf에서 격자 코드(첫 번째 문자열 컬럼)를 읽는다. shp와 같은 순서."""
    data = Path(dbf_path).read_bytes()
    n_rec, header_len, rec_len = struct.unpack("<IHH", data[4:12])
    fields, pos = [], 32
    while data[pos] != 0x0D:
        name = data[pos:pos + 11].split(b"\x00")[0].decode("ascii", "ignore")
        fields.append((name, data[pos + 16]))
        pos += 32
    codes = []
    for i in range(n_rec):
        rec = data[header_len + i * rec_len + 1: header_len + (i + 1) * rec_len]
        off = 0
        row = {}
        for name, length in fields:
            row[name] = rec[off:off + length].decode("utf-8", "ignore").strip()
            off += length
        codes.append(row)
    return pd.DataFrame(codes)


def load_cells():
    """격자 코드 -> 격자 (col, row). col = floor(x / 500), row = floor(y / 500)."""
    rows = []
    for shp in sorted(glob.glob(str(RAW_DIR / "_grid_border_*" / "grid_*_500M.shp"))):
        boxes = shp_boxes(shp)
        dbf = read_dbf_codes(shp[:-4] + ".dbf")
        code_col = next(c for c in dbf.columns if dbf[c].astype(str).str.len().between(8, 12).all() and not dbf[c].str.isdigit().all())
        assert len(boxes) == len(dbf), shp
        rows.append(pd.DataFrame({"격자": dbf[code_col].values, "col": (boxes[:, 0] // CELL).astype(int), "row": (boxes[:, 1] // CELL).astype(int)}))
    return pd.concat(rows, ignore_index=True).drop_duplicates("격자")


def load_stats(cells):
    """연도별 격자 통계 -> {연도: DataFrame(index=(col,row), columns=종사자/사업체/인구/가구)}"""
    long = []
    for kind, code in ITEMS.items():
        for f in glob.glob(str(RAW_DIR / "_census_reqdoc_*" / f"*_{kind}_*_500M.csv")):
            d = read_csv_any(f)
            d = d[d["항목"] == code]
            d["연도"] = d["연도"].astype(int).replace({9023: 2023})
            d["종류"] = kind
            long.append(d[["연도", "격자", "종류", "값"]])
    long = pd.concat(long).merge(cells, on="격자", how="left")
    long = long.dropna(subset=["col"])
    wide = long.pivot_table(index=["연도", "col", "row"], columns="종류", values="값", aggfunc="sum").fillna(0)
    return wide


def neighbor_sum(table, col_name, years):
    """3x3 이웃 합. table: (연도, col, row) 인덱스 DataFrame."""
    out = {}
    for y in years:
        t = table.xs(y, level="연도")[col_name]
        s = {}
        for (c, r), v in t.items():
            for dc in (-1, 0, 1):
                for dr in (-1, 0, 1):
                    s[(c + dc, r + dr)] = s.get((c + dc, r + dr), 0) + v
        out[y] = s
    return out


def build_pair(base_period, compare_period, cells_stats):
    wide, near = cells_stats
    year = int(base_period[:4])
    in_path = INTERIM_DIR / f"sangga_4industries_brand_{base_period}_{compare_period}.csv"
    df = pd.read_csv(in_path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    x, y = TO_5179.transform(pd.to_numeric(df["경도"]).values, pd.to_numeric(df["위도"]).values)
    col, row = (x // CELL).astype(int), (y // CELL).astype(int)
    stats = wide.xs(year, level="연도")
    keys = list(zip(col, row))
    in_range = pd.Series(keys).isin(set(near["cells"])).values
    for kind, name in [("종사자", "격자_종사자"), ("사업체", "격자_사업체수"), ("인구", "격자_인구"), ("가구", "격자_가구")]:
        lookup = stats[kind].to_dict()
        df[name] = [lookup.get(k, 0) if ok else np.nan for k, ok in zip(keys, in_range)]
    for kind, name in [("종사자", "격자_종사자_주변"), ("인구", "격자_인구_주변")]:
        lookup = near[kind][year]
        df[name] = [lookup.get(k, 0) if ok else np.nan for k, ok in zip(keys, in_range)]
    df["격자_종사자_대_인구"] = df["격자_종사자"].astype(float) / (df["격자_인구"].astype(float) + 1)
    out_path = INTERIM_DIR / f"sangga_4industries_grid_{base_period}_{compare_period}.csv"
    df.to_csv(out_path, index=False, encoding="utf-8-sig")
    print(f"[T={base_period}] 격자 범위 안 {in_range.mean():.1%}, 종사자 중앙값 {df['격자_종사자'].astype(float).median():.0f}, "
          f"인구 중앙값 {df['격자_인구'].astype(float).median():.0f} -> {out_path.name}")


def main():
    cells = load_cells()
    wide = load_stats(cells)
    years = sorted(wide.index.get_level_values("연도").unique())
    near = {"cells": set(zip(cells["col"], cells["row"])),
            "종사자": neighbor_sum(wide, "종사자", years), "인구": neighbor_sum(wide, "인구", years)}
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period, (wide, near))


if __name__ == "__main__":
    main()
