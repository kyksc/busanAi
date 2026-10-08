"""
업종 경기 피처. 통계청 서비스업생산지수(KOSIS DT_1KC2020, 월별, 전국, 2020-01~)로 업종의 경기 흐름을 점포에 붙인다.
지역 구분이 없는 전국 지수지만 **시점 T까지의 값만** 써서 시점 문제가 없는 이력 피처다 (공시지가·시간 매출 등 2023년 값 한 장과 다름).

업종 대응: 카페 = 주점 및 비알코올 음료점업, 치킨 = 음식점업, 편의점 = 종합 소매업, 미용실 = 미용, 욕탕 및 유사 서비스업

  업종경기_수준      T 직전 12개월 불변지수 평균
  업종경기_모멘텀    최근 3개월 계절조정지수 평균 / 12개월 계절조정지수 평균 - 1
  업종경기_전년비    T 직전 12개월 평균 / 그 전 12개월 평균 - 1 (2020년 시점은 2019년 지수가 없어 결측)
  업종경기_변동성    12개월 불변지수의 표준편차 / 평균

한계: 값이 (업종, 시점) 20가지뿐이라 모델이 연도 구분 표시로 쓸 수 있다 (학습 연도 3개로는 연도 효과를 일반화하기 어렵다).

입력: data/raw/101_DT_1KC2020_*.csv (CP949), data/interim/sangga_4industries_rent_{T}_{비교}.csv
출력: data/interim/sangga_4industries_index_{T}_{비교}.csv
"""
from pathlib import Path

import pandas as pd

from build_labels import PAIRS

ROOT = Path(__file__).resolve().parent.parent
INTERIM_DIR = ROOT / "data" / "interim"
INDEX_INDUSTRY = {"카페": "주점 및 비알코올 음료점업", "치킨": "음식점업", "편의점": "종합 소매업",
                  "미용실": "미용, 욕탕 및 유사 서비스업"}
NEW_COLS = ["업종경기_수준", "업종경기_모멘텀", "업종경기_전년비", "업종경기_변동성"]


def load_index():
    path = sorted((ROOT / "data" / "raw").glob("101_DT_1KC2020_*.csv"))[-1]
    d = pd.read_csv(path, dtype=str, encoding="cp949")
    months = [c for c in d.columns if c.endswith("월")]
    for c in months:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    rename = {c: pd.Period(c.replace(" 월", "").replace(".", "-"), freq="M") for c in months}
    return d.rename(columns=rename), list(rename.values())


def industry_table():
    d, months = load_index()
    out = {}
    for industry, name in INDEX_INDUSTRY.items():
        rows = d[d["업종별"] == name].drop_duplicates(["항목"])  # 같은 이름이 여러 번 나오는 업종이 있다
        const = rows[rows["항목"] == "불변지수"].iloc[0]
        sa = rows[rows["항목"] == "계절조정지수"].iloc[0]
        for t_year in range(2020, 2026):  # 2025는 서비스(serving_features.py)의 기준 시점
            end = pd.Period(f"{t_year}-12", freq="M")
            cur = [m for m in months if end - 11 <= m <= end]
            prev = [m for m in months if end - 23 <= m <= end - 12]
            last3 = [m for m in months if end - 2 <= m <= end]
            level = const[cur].mean()
            out[(industry, f"{t_year}12")] = {
                "업종경기_수준": level,
                "업종경기_모멘텀": sa[last3].mean() / sa[cur].mean() - 1,
                "업종경기_전년비": level / const[prev].mean() - 1 if len(prev) == 12 else None,
                "업종경기_변동성": const[cur].std() / level,
            }
    return out


def build_pair(base_period, compare_period, table):
    in_path = INTERIM_DIR / f"sangga_4industries_rent_{base_period}_{compare_period}.csv"
    out_path = INTERIM_DIR / f"sangga_4industries_index_{base_period}_{compare_period}.csv"
    df = pd.read_csv(in_path, dtype=str, encoding="utf-8-sig", keep_default_na=False)
    for col in NEW_COLS:
        df[col] = [table[(ind, base_period)][col] for ind in df["상권업종소분류명"]]
        df[col] = df[col].map(lambda v: "" if v is None or pd.isna(v) else f"{v:.6g}")
    df.to_csv(out_path, index=False, encoding="utf-8-sig")


def main():
    table = industry_table()
    print("업종 x 시점 경기 피처 (불변지수 12개월 평균 / 모멘텀 / 전년비)")
    for ind in INDEX_INDUSTRY:
        print(" ", ind, [f"{t}: {v['업종경기_수준']:.1f}/{v['업종경기_모멘텀'] * 100:+.1f}%/"
                         + (f"{v['업종경기_전년비'] * 100:+.1f}%" if v['업종경기_전년비'] is not None else "-")
                         for (i, t), v in table.items() if i == ind])
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period, table)


if __name__ == "__main__":
    main()
