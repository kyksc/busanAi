"""
인구 피처 5종을 행정동 단위로 계산해 붙인다 (PRD 7.3 "인구" 그룹).

  동총인구      = 주민등록 인구 계
  20대비율      = 만20~29세 인구 / 동총인구
  30-40대비율   = 만30~49세 인구 / 동총인구
  1인가구비율   = 1인세대 / 전체세대수
  세대당인구    = 동총인구 / 전체세대수

시점 규칙: 기준시점 T의 12월 말 통계를 쓴다 (PRD 7.3 "T 시점(예: 12월) 기준").

조인 키는 (시군구명, 행정동명)이다. 두 데이터의 행정동 코드 체계가 달라
(상가정보 8자리 vs 주민등록 행정기관코드 10자리) 이름으로 맞춘다.
주민등록 쪽은 "구서제1동"처럼 번호 앞에 "제"를 붙이므로 그 표기만 제거한다
("거제1동"의 '제'는 동 이름 일부라 지우면 안 된다).

상가정보 원본은 최신 행정동으로 소급 표기되어 있어 T 시점 인구통계와 동 이름이 어긋날 수 있다.
알려진 경우는 DONG_FALLBACK으로 T 시점 이름을 대신 찾는다.
  - 강서구 신호동: 2023년 녹산동에서 분동. 그 전에는 녹산동 통계(신호동 포함)를 쓴다.
  - 기장군 일광읍: KOSIS 2020~2021 표기는 일광면.
그 밖에 인구통계에 없는 동은 결측(빈 값)으로 남긴다.

입력: data/raw/주민등록_성별연령별인구_행정동_{T}31.csv   (전국, CP949, 2022~)
      data/raw/주민등록_세대원수별세대수_행정동_{T}31.csv  (전국, CP949, 2022~)
      data/raw/KOSIS_인구5세별_행정동_202012_202112.csv    (부산만, CP949, 2020~2021 대체 출처)
        data.go.kr 이력은 2022-02부터만 있어 2020-12/2021-12는 KOSIS(DT_1B04005N)로 받았다.
        시군구명 컬럼이 없고 "구 총계행 -> 그 구의 동 목록" 순서로만 구분되어 있어 순서를 따라간다.
        세대수는 이 표에 없어 2020-12/2021-12는 1인가구비율/세대당인구가 결측이다.
      data/interim/sangga_4industries_trend_{T}_{비교}.csv
출력: data/interim/sangga_4industries_pop_{T}_{비교}.csv
"""
import csv
import re
from pathlib import Path

from build_labels import PAIRS

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
INTERIM_DIR = Path(__file__).resolve().parent.parent / "data" / "interim"

POP_TEMPLATE = "주민등록_성별연령별인구_행정동_{period}31.csv"
HH_TEMPLATE = "주민등록_세대원수별세대수_행정동_{period}31.csv"
SIDO = "부산광역시"

KOSIS_POP_PATH = RAW_DIR / "KOSIS_인구5세별_행정동_202012_202112.csv"
KOSIS_PERIOD_COL = {"202012": "2020.12 월", "202112": "2021.12 월"}
GU_NAMES = {
    "중구", "서구", "동구", "영도구", "부산진구", "동래구", "남구", "북구",
    "해운대구", "사하구", "금정구", "강서구", "연제구", "수영구", "사상구", "기장군",
}

DONG_FALLBACK = {
    ("강서구", "신호동"): ("강서구", "녹산동"),
    ("기장군", "일광읍"): ("기장군", "일광면"),
}

_NUMBERED_DONG_RE = re.compile(r"제(\d+동)$")


def normalize_jumin_dong(name):
    return _NUMBERED_DONG_RE.sub(r"\1", name.strip())


def to_int(value):
    return int(value.replace(",", "").strip() or 0)


def load_population_kosis(period):
    """KOSIS 5세별 인구(부산만, 2020-12/2021-12)를 읽는다. 시군구명이 없어 행 순서로 구를 따라간다."""
    value_col = KOSIS_PERIOD_COL[period]
    totals = {}  # (구, 동) -> {age_band: total}
    with open(KOSIS_POP_PATH, encoding="cp949", newline="") as f:
        reader = csv.DictReader(f)
        current_gu = None
        for row in reader:
            region = row["행정구역(동읍면)별"].strip()
            if region == SIDO:
                continue
            if region in GU_NAMES:
                current_gu = region
                continue
            if row["항목"] != "총인구수[명]" or current_gu is None:
                continue
            key = (current_gu, normalize_jumin_dong(region))
            totals.setdefault(key, {})[row["5세별"].strip()] = to_int(row[value_col])

    result = {}
    for key, bands in totals.items():
        age20 = sum(bands.get(f"{a} - {a+4}세", 0) for a in (20, 25))
        age3040 = sum(bands.get(f"{a} - {a+4}세", 0) for a in (30, 35, 40, 45))
        result[key] = {"total": bands.get("계", 0), "age20": age20, "age3040": age3040}
    return result


def load_population(period):
    if period in KOSIS_PERIOD_COL:
        return load_population_kosis(period)

    path = RAW_DIR / POP_TEMPLATE.format(period=period)
    result = {}
    with open(path, encoding="cp949", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        # 연도마다 "만20세남자"(2022) / "20세남자"(2023~) 로 표기가 달라 "만"과 공백을 지워 맞춘다.
        col = {h.replace(" ", "").removeprefix("만"): i for i, h in enumerate(header)}
        age20 = [col[f"{a}세{s}"] for a in range(20, 30) for s in ("남자", "여자")]
        age3040 = [col[f"{a}세{s}"] for a in range(30, 50) for s in ("남자", "여자")]
        for row in reader:
            if row[col["시도명"]] != SIDO:
                continue
            key = (row[col["시군구명"]].strip(), normalize_jumin_dong(row[col["읍면동명"]]))
            result[key] = {
                "total": to_int(row[col["계"]]),
                "age20": sum(to_int(row[i]) for i in age20),
                "age3040": sum(to_int(row[i]) for i in age3040),
            }
    return result


def load_households(period):
    path = RAW_DIR / HH_TEMPLATE.format(period=period)
    if not path.exists():
        return {}  # 2020-12/2021-12는 세대수 원본을 아직 못 구함 (1인가구비율/세대당인구 결측 처리)
    result = {}
    with open(path, encoding="cp949", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row["시도명"] != SIDO:
                continue
            key = (row["시군구명"].strip(), normalize_jumin_dong(row["읍면동명"]))
            result[key] = {
                "households": to_int(row["전체세대수"]),
                "single": to_int(row["1인세대"]),
            }
    return result


def ratio(numerator, denominator):
    return f"{numerator / denominator:.4f}" if denominator else ""


def build_pair(base_period, compare_period):
    population = load_population(base_period)
    households = load_households(base_period)

    in_path = INTERIM_DIR / f"sangga_4industries_trend_{base_period}_{compare_period}.csv"
    out_path = INTERIM_DIR / f"sangga_4industries_pop_{base_period}_{compare_period}.csv"
    new_cols = ["동총인구", "20대비율", "30-40대비율", "1인가구비율", "세대당인구"]

    with open(in_path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames + new_cols
        rows = list(reader)

    missing = set()
    for row in rows:
        key = (row["시군구명"], row["행정동명"])
        lookup = key if key in population else DONG_FALLBACK.get(key, key)
        pop = population.get(lookup)
        hh = households.get(lookup)
        if pop is None or (hh is None and households):
            # households가 통째로 없는 시점(2020-12/2021-12)은 동 매칭 실패로 취급하지 않는다.
            missing.add(key)

        row["동총인구"] = pop["total"] if pop else ""
        row["20대비율"] = ratio(pop["age20"], pop["total"]) if pop else ""
        row["30-40대비율"] = ratio(pop["age3040"], pop["total"]) if pop else ""
        row["1인가구비율"] = ratio(hh["single"], hh["households"]) if hh else ""
        row["세대당인구"] = ratio(pop["total"], hh["households"]) if (pop and hh) else ""

    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    missing_rows = sum(1 for r in rows if (r["시군구명"], r["행정동명"]) in missing)
    print(f"[T={base_period}] 인구 피처 결합 완료 -> {out_path}")
    print(f"  인구통계 미매칭 행정동 {len(missing)}개 {sorted(missing)} / 영향 {missing_rows}건 (결측 처리)")
    print()


def main():
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period)


if __name__ == "__main__":
    main()
