"""
개별공시지가 피처 (PRD 7.3.2 ②, 임대료 수준의 대리 변수). 점포 필지의 ㎡당 공시지가를 붙인다.

  공시지가         점포가 있는 필지의 개별공시지가(원/㎡)
  공시지가_동내백분위  같은 법정동·같은 스냅샷 점포들 안에서의 공시지가 백분위 (0~1). 동 안에서 "비싼 자리인가"

조인 키: 상가정보 `지번코드`(19자리) = 공시지가 `고유번호`(PNU, 19자리). 4업종 점포의 99%가 매칭된다.

한계 (중요): 가진 파일이 기준연도 2026 한 해뿐이다 (V-World AL_D151_26_20260526.csv).
모든 시점 T(2020~2024)에 2026년 값을 쓰므로 T 이후의 가격 변동이 섞인다. 지역 간 순위는 해마다 거의
변하지 않아 임대료 수준의 근사치로 쓰지만, T 연도 값을 구하면(연도별 파일) 교체해야 한다.
서비스에서는 2026년 값이 현재 값이라 문제없다.

입력: data/raw/AL_D151_26_20260526.csv (CP949), data/interim/sangga_4industries_licensehist_{T}_{비교}.csv
출력: data/interim/sangga_4industries_landprice_{T}_{비교}.csv
"""
from pathlib import Path

import pandas as pd

from build_labels import PAIRS, load_rows

ROOT = Path(__file__).resolve().parent.parent
LAND_PATH = ROOT / "data" / "raw" / "AL_D151_26_20260526.csv"
INTERIM_DIR = ROOT / "data" / "interim"


def load_prices():
    d = pd.read_csv(LAND_PATH, dtype=str, encoding="cp949", usecols=["고유번호", "공시지가"])
    d["공시지가"] = pd.to_numeric(d["공시지가"], errors="coerce")
    return d.drop_duplicates("고유번호").set_index("고유번호")["공시지가"]


def build_pair(base_period, compare_period, prices):
    in_path = INTERIM_DIR / f"sangga_4industries_licensehist_{base_period}_{compare_period}.csv"
    out_path = INTERIM_DIR / f"sangga_4industries_landprice_{base_period}_{compare_period}.csv"
    df = pd.read_csv(in_path, dtype=str, encoding="utf-8-sig", keep_default_na=False)
    # 라벨 단계에서 지번코드를 버리므로 T 스냅샷 원본에서 점포 번호로 가져온다
    parcel = {r["상가업소번호"]: r["지번코드"] for r in load_rows(base_period)}
    df["공시지가"] = df["상가업소번호"].map(parcel).map(prices)
    df["공시지가_동내백분위"] = df.groupby("법정동명")["공시지가"].rank(pct=True)
    df["공시지가"] = df["공시지가"].map(lambda v: "" if pd.isna(v) else f"{v:.0f}")
    df["공시지가_동내백분위"] = df["공시지가_동내백분위"].map(lambda v: "" if pd.isna(v) else f"{v:.4f}")
    df.to_csv(out_path, index=False, encoding="utf-8-sig")
    matched = (df["공시지가"] != "").mean()
    print(f"[T={base_period}] 공시지가 매칭 {matched:.1%} -> {out_path.name}")


def main():
    prices = load_prices()
    print(f"공시지가 {len(prices):,}필지 로드")
    for base_period, compare_period in PAIRS:
        build_pair(base_period, compare_period, prices)


if __name__ == "__main__":
    main()
