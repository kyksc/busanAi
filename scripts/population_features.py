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

행정동 분동·통폐합으로 T 시점 인구통계에 없는 동은 결측(빈 값)으로 남긴다.
(예: 강서구 신호동은 2023년 분동이라 2022-12 인구통계에 없다. 상가정보 원본은
2025년에 재발행되며 최신 행정동으로 소급 표기되어 있어 이런 불일치가 생긴다.)

입력: data/raw/주민등록_성별연령별인구_행정동_{T}31.csv   (전국, CP949)
      data/raw/주민등록_세대원수별세대수_행정동_{T}31.csv  (전국, CP949)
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

_NUMBERED_DONG_RE = re.compile(r"제(\d+동)$")


def normalize_jumin_dong(name):
    return _NUMBERED_DONG_RE.sub(r"\1", name.strip())


def to_int(value):
    return int(value.replace(",", "").strip() or 0)


def load_population(period):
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
        pop = population.get(key)
        hh = households.get(key)
        if pop is None or hh is None:
            missing.add(key)
            for c in new_cols:
                row[c] = ""
            continue
        row["동총인구"] = pop["total"]
        row["20대비율"] = ratio(pop["age20"], pop["total"])
        row["30-40대비율"] = ratio(pop["age3040"], pop["total"])
        row["1인가구비율"] = ratio(hh["single"], hh["households"])
        row["세대당인구"] = ratio(pop["total"], hh["households"])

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
