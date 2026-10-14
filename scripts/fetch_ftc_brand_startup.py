"""
공정위 가맹정보 "브랜드별 창업 금액 현황"(data.go.kr 15110265, FftcBrandFntnStatsService/getBrandFntnStats)을
연도별로 받아 data/raw/에 저장한다. 키·방식은 fetch_ftc_brand_stats.py와 같다 (.env FTC_BRAND_LIST_KEY, 요청변수 yr).
금액 단위는 원본 그대로(천원 추정). 가맹금(jngBzmnJngAmt), 교육비(jngBzmnEduAmt), 보증금(jngBzmnAssrncAmt),
기타(jngBzmnEtcAmt), 합계(smtnAmt).
출력: data/raw/ftc_brand_startup_{연도}.csv
"""
import csv
import json
import time
import urllib.request

from fetch_ftc_brand_stats import PAGE_SIZE, RAW_DIR, load_key

ENDPOINT = "https://apis.data.go.kr/1130000/FftcBrandFntnStatsService/getBrandFntnStats"
YEARS = range(2018, 2026)  # 2018~2025 (2018·2025는 2026-10-14에 제공 확인)
FIELDS = ["yr", "indutyLclasNm", "indutyMlsfcNm", "corpNm", "brandNm", "jngBzmnJngAmt", "jngBzmnEduAmt",
          "jngBzmnAssrncAmt", "jngBzmnEtcAmt", "smtnAmt"]


def fetch_page(key, year, page):
    url = f"{ENDPOINT}?serviceKey={key}&pageNo={page}&numOfRows={PAGE_SIZE}&resultType=json&yr={year}"
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                body = json.loads(r.read().decode("utf-8"))
            if body.get("resultCode") != "00":
                raise RuntimeError(body.get("resultMsg"))
            return body
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2)


def main():
    key = load_key()
    for year in YEARS:
        first = fetch_page(key, year, 1)
        total = int(first["totalCount"])
        items = list(first.get("items") or [])
        for page in range(2, (total + PAGE_SIZE - 1) // PAGE_SIZE + 1):
            items.extend(fetch_page(key, year, page).get("items") or [])
        out = RAW_DIR / f"ftc_brand_startup_{year}.csv"
        with open(out, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(items)
        print(f"{year}: {len(items)}/{total}건 -> {out.name}")


if __name__ == "__main__":
    main()
