"""
공정위 가맹정보 브랜드 목록(data.go.kr 15125467)을 기준년도별로 받아 data/raw/에 저장한다.

필요: 레포 루트 .env 에 FTC_BRAND_LIST_KEY=<일반인증키>
출력: data/raw/ftc_brands_{연도}.csv

기준년도 Y 목록은 Y년에 등록된 정보공개서 기준이다. 2019~2020년은 2021년 이후보다
브랜드 수가 크게 적다 (6천~7천 vs 1만 1천~1만 2천).
"""
import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
ENDPOINT = "https://apis.data.go.kr/1130000/FftcBrandRlsInfo2_Service/getBrandinfo"
YEARS = range(2018, 2026)  # 2018~2025 (2018·2025는 2026-10-14에 제공 확인)
PAGE_SIZE = 1000
FIELDS = ["jngBizCrtraYr", "brandMnno", "brandNm", "indutyLclasNm", "indutyMlsfcNm",
          "majrGdsNm", "jngBizStrtDate", "jnghdqrtrsMnno", "corpNm"]


def load_key():
    for line in open(ROOT / ".env", encoding="utf-8"):
        if line.startswith("FTC_BRAND_LIST_KEY="):
            key = line.split("=", 1)[1].strip()
            return key if "%" in key else urllib.parse.quote(key, safe="")
    sys.exit(".env에 FTC_BRAND_LIST_KEY가 없음")


def fetch_page(key, year, page):
    url = (f"{ENDPOINT}?serviceKey={key}&pageNo={page}&numOfRows={PAGE_SIZE}"
           f"&resultType=json&jngBizCrtraYr={year}")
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


def fetch_year(key, year):
    first = fetch_page(key, year, 1)
    total = int(first["totalCount"])
    items = list(first.get("items") or [])
    for page in range(2, (total + PAGE_SIZE - 1) // PAGE_SIZE + 1):
        items.extend(fetch_page(key, year, page).get("items") or [])
    out_path = RAW_DIR / f"ftc_brands_{year}.csv"
    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(items)
    print(f"{year}: {len(items)}/{total}건 -> {out_path.name}")


def main():
    key = load_key()
    for year in YEARS:
        fetch_year(key, year)


if __name__ == "__main__":
    main()
