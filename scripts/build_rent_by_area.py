"""
한국부동산원 임대동향조사 "지역별 임대료"(소규모·중대형·집합 상가, 천원/㎡)에서 부산 상권의 분기 시계열(2020Q1~2026Q2)과 상권 대표 좌표를 만든다.

입력: data/raw/임대동향 지역별 임대료*_{소규모 상가|중대형 상가|집합 상가}.csv (CP949, 머리글 3줄, 기간별 4개 파일)
      data/raw/상가(상권)정보_부산_202512.csv (좌표를 상가 밀집 위치로 정할 때)
출력: data/service/rent_by_area.json

상권 이름: 파일마다 "서면/전포"와 "서면전포"처럼 표기가 달라 rent_features.norm_name으로 '/'와 공백을 없애 맞춘다. 집합 상가의 "서면"(2020년 4분기만)은
      같은 시리즈의 "서면전포" 빈 분기와 겹치지 않아 서면전포로 합친다.
좌표: 기존 20곳은 rent_features.CENTERS(지하철역 또는 대략 좌표)를 그대로 쓴다. 집합 상가에만 있는 상권은 상가정보 점포 밀집 위치로 정한다
      (정관신도시=정관읍, 민락공원=민락동, 점포가 가장 밀집한 지점. 화명역=화명 지하철역). 명지국제도시·명지오션시티는 같은 명지동 안에 밀집 지점이 둘이고,
      센텀마린시티는 우동의 두 밀집지(센텀시티·마린시티)라 어느 쪽인지 정할 수 없어 좌표 미확정으로 두고 지도에서 뺀다(시계열은 유지).
      "현대백화점주변"은 위치가 불분명해 제외한다.
"""
import json
import sys
from pathlib import Path

import numpy as np
from pyproj import Transformer
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import access_features as acc  # noqa: E402
import build_labels as bl  # noqa: E402
import rent_features as rf  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "service" / "rent_by_area.json"
TYPES = ["소규모 상가", "중대형 상가", "집합 상가"]
EXCLUDED = {"현대백화점주변": "위치가 불분명해 좌표를 정하지 않았다"}
UNPLACED = {
    "명지국제도시": "명지동 안에 점포 밀집 지점이 둘(35.098,128.920 / 35.093,128.908)이라 어느 쪽인지 정할 수 없다",
    "명지오션시티": "명지국제도시와 같은 명지동의 밀집 지점 둘 중 어느 쪽인지 정할 수 없다",
    "센텀마린시티": "우동의 두 밀집지(센텀시티 35.168,129.131 / 마린시티 35.161,129.158) 중 어느 쪽인지 정할 수 없다",
}
DISPLAY = {rf.norm_name(k): k for k in rf.CENTERS}  # 파일의 "서면전포"를 "서면/전포"로 보여 준다
to_ll = Transformer.from_crs("EPSG:5179", "EPSG:4326", always_xy=True)


def densest(rows_xy, legal_dong_mask):
    """법정동 안에서 반경 200m 이웃 점포가 가장 많은 점포의 좌표(5179)."""
    p = rows_xy[legal_dong_mask]
    cnt = np.array([len(x) for x in cKDTree(p).query_ball_point(p, 200)])
    return tuple(p[int(cnt.argmax())]), int(cnt.max())


def main():
    series = {t: rf.rent_series(t) for t in TYPES}
    # 집합 상가: "서면"(2020년 4분기만)을 "서면전포"에 합친다
    s = series["집합 상가"]
    a, b = s.loc["서면"].notna(), s.loc["서면전포"].notna()
    assert not (a & b).any(), "서면과 서면전포의 분기가 겹친다"
    s.loc["서면전포"] = s.loc["서면전포"].combine_first(s.loc["서면"])
    series["집합 상가"] = s.drop(index="서면")
    quarters = sorted(set().union(*[set(x.columns) for x in series.values()]))

    centers = rf.center_coords()  # norm 이름 -> (x, y) EPSG:5179
    rows = bl.load_rows("202512")
    xy = bl.to_xy(rows)
    legal = np.array([r["법정동명"] for r in rows])
    stations, st_xy = acc.load_stations()
    st = {}
    for n, c in zip(stations, st_xy):
        st.setdefault(n, tuple(c))
    method = {k: "지하철역" if isinstance(v, str) else "대략 좌표" for k, v in rf.CENTERS.items()}
    extra = {}
    extra["화명역"] = (st["화명"], "지하철역(화명)")
    for name, dong in (("정관신도시", "정관읍"), ("민락공원", "민락동")):
        pt, n = densest(xy, legal == dong)
        extra[name] = (pt, f"상가 밀집 위치({dong}, 반경 200m 점포 {n}곳)")

    names = []
    for t in TYPES:
        for n in series[t].index:
            if n != "부산" and n not in names:
                names.append(n)
    areas, report = [], {"좌표 확정": [], "좌표 미확정(지도에서 제외)": [], "제외": []}
    for n in names:
        disp = DISPLAY.get(n, n)
        entry = {"name": disp, "file_name": n, "types": {}}
        for t in TYPES:
            if n in series[t].index:
                entry["types"][t] = [None if np.isnan(v) else round(float(v), 1) for v in series[t].loc[n].reindex(quarters)]
        if n in EXCLUDED:
            entry.update(lat=None, lon=None, coord="제외", coord_note=EXCLUDED[n]); report["제외"].append(disp)
        elif n in centers:
            lon, lat = to_ll.transform(*centers[n])
            entry.update(lat=round(lat, 5), lon=round(lon, 5), coord=method[disp] if disp in method else "기존", coord_note="rent_features.CENTERS")
            report["좌표 확정"].append(disp)
        elif n in extra:
            lon, lat = to_ll.transform(*extra[n][0])
            entry.update(lat=round(lat, 5), lon=round(lon, 5), coord="집합 상가 전용", coord_note=extra[n][1]); report["좌표 확정"].append(disp)
        elif n in UNPLACED:
            entry.update(lat=None, lon=None, coord="미확정", coord_note=UNPLACED[n]); report["좌표 미확정(지도에서 제외)"].append(disp)
        else:
            raise SystemExit(f"좌표 규칙이 없는 상권: {n}")
        areas.append(entry)

    busan = {t: [None if np.isnan(v) else round(float(v), 1) for v in series[t].loc["부산"].reindex(quarters)] for t in TYPES}
    meta = {
        "source": "한국부동산원 임대동향조사 지역별 임대료", "unit": "천원/㎡", "types": TYPES, "quarters": quarters,
        "note": "상권 평균 임대료입니다. 가게 한 곳의 월세가 아닙니다.",
        "score_note": "임대료를 피처로 넣어도 AUC가 오르지 않아(0.657 → 0.657) 점수에는 쓰지 않고 정보로만 보여 줍니다.",
        "near_limit_m": 2000, "alias": {"서면": "서면전포"}, "excluded": EXCLUDED, "unplaced": UNPLACED,
        "name_map": {n: DISPLAY.get(n, n) for n in names},
        "files": "임대동향 지역별 임대료(2020년)·(2021년)·(2022년~)·(2024년3분기~) x 소규모·중대형·집합 상가",
    }
    OUT.write_text(json.dumps({"meta": meta, "busan": busan, "areas": areas}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"저장 {OUT} {OUT.stat().st_size/1e3:.0f}KB, 상권 {len(areas)}곳, 분기 {quarters[0]}~{quarters[-1]} ({len(quarters)}개)")
    for k, v in report.items():
        print(f"  {k} {len(v)}곳: {', '.join(v)}")
    for t in TYPES:
        have = [a["name"] for a in areas if t in a["types"] and a["lat"] is not None]
        print(f"  {t}: 시계열 있는 상권 {sum(t in a['types'] for a in areas)}곳, 지도에 표시 {len(have)}곳")


if __name__ == "__main__":
    main()
