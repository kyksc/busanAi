"""
공정위 가맹정보 "브랜드 가맹점 및 직영점정보"(data.go.kr 15125490, FftcBrandFrcsDropInfo3_Service/getbrandFrcsDmsstus2)를
기준년도별로 받아 브랜드의 부산 점포 수와 전국 합계를 data/raw/에 저장한다. 요청변수는 jngBizCrtraYr (기준년도).
응답은 브랜드 x 지역(시도) 행이라 연도당 약 18만 행이다 (지역 필터 변수는 없다). 부산 행만 남기고,
같은 브랜드의 전국 가맹점·직영점 합계를 붙인다. 호출 수는 연도당 약 190회 (개발계정 하루 1만 회 한도 안).
키·방식은 fetch_ftc_brand_stats.py와 같다 (.env FTC_BRAND_LIST_KEY).
출력: data/raw/ftc_brand_area_{연도}.csv
      컬럼: jngBizCrtraYr, brandMnno, acntgYr(회계연도), 부산_가맹점수, 부산_직영점수, 전국_가맹점수, 전국_직영점수
"""
import csv
import json
import sys
import time
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from fetch_ftc_brand_stats import PAGE_SIZE, RAW_DIR, load_key

ENDPOINT = "https://apis.data.go.kr/1130000/FftcBrandFrcsDropInfo3_Service/getbrandFrcsDmsstus2"
YEARS = range(2018, 2026)  # 2018~2025 (2018·2025는 2026-10-14에 제공 확인)
WORKERS = 6
CITY = sys.argv[1] if len(sys.argv) > 1 else "부산"  # 서울: python fetch_ftc_brand_area.py 서울 -> ftc_brand_area_서울_{연도}.csv


def fetch_page(key, year, page):
    url = f"{ENDPOINT}?serviceKey={key}&pageNo={page}&numOfRows={PAGE_SIZE}&resultType=json&jngBizCrtraYr={year}"
    for attempt in range(5):
        try:
            with urllib.request.urlopen(url, timeout=90) as r:
                body = json.loads(r.read().decode("utf-8"))
            if body.get("resultCode") != "00":
                raise RuntimeError(body.get("resultMsg"))
            return body
        except Exception:
            if attempt == 4:
                raise
            time.sleep(3 * (attempt + 1))


def fetch_year(key, year):
    first = fetch_page(key, year, 1)
    total = int(first["totalCount"])
    pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    with ThreadPoolExecutor(WORKERS) as pool:
        bodies = [first] + list(pool.map(lambda p: fetch_page(key, year, p), range(2, pages + 1)))
    national = defaultdict(lambda: [0, 0])
    busan = {}
    for body in bodies:
        for it in body.get("items") or []:
            b = it["brandMnno"]
            national[b][0] += int(it.get("frcsCnt") or 0)
            national[b][1] += int(it.get("dmsCnt") or 0)
            if it.get("areaNm") == CITY:
                busan[b] = (it.get("acntgYr"), int(it.get("frcsCnt") or 0), int(it.get("dmsCnt") or 0))
    out = RAW_DIR / (f"ftc_brand_area_{year}.csv" if CITY == "부산" else f"ftc_brand_area_{CITY}_{year}.csv")
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["jngBizCrtraYr", "brandMnno", "acntgYr", f"{CITY}_가맹점수", f"{CITY}_직영점수", "전국_가맹점수", "전국_직영점수"])
        for b, (acnt, frcs, dms) in busan.items():
            w.writerow([year, b, acnt, frcs, dms, national[b][0], national[b][1]])
    print(f"{year}: 전체 {total:,}행 중 {CITY} 브랜드 {len(busan):,}개, 전국 브랜드 {len(national):,}개 -> {out.name}", flush=True)


def main():
    key = load_key()
    for year in YEARS:
        fetch_year(key, year)


if __name__ == "__main__":
    main()
