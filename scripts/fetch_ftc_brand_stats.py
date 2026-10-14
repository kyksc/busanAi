"""
공정위 가맹정보 "브랜드별 가맹점 현황"(data.go.kr 15110241, getBrandFrcsStats)을 연도별로 받아 data/raw/에 저장한다.
필요: 레포 루트 .env 에 FTC_BRAND_LIST_KEY (data.go.kr 계정 인증키는 활용신청한 API 전체에 공통으로 쓰인다)
요청변수는 yr (기준년도). 응답: 브랜드별 가맹점 수, 신규 개점, 계약 종료·해지, 명의 변경, 평균 매출액, 면적당 평균 매출액.
출력: data/raw/ftc_brand_stats_{연도}.csv
"""
import csv
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
ENDPOINT = "https://apis.data.go.kr/1130000/FftcBrandFrcsStatsService/getBrandFrcsStats"
YEARS = range(2018, 2026)  # 2018~2025 (2018·2025는 2026-10-14에 제공 확인)
PAGE_SIZE = 1000
FIELDS = ["yr", "indutyLclasNm", "indutyMlsfcNm", "corpNm", "brandNm", "frcsCnt", "newFrcsRgsCnt", "ctrtEndCnt",
          "ctrtCncltnCnt", "nmChgCnt", "avrgSlsAmt", "arUnitAvrgSlsAmt"]


def load_key():
    for line in open(ROOT / ".env", encoding="utf-8"):
        if line.startswith("FTC_BRAND_LIST_KEY="):
            key = re.sub(r"[\s\x00-\x1f]", "", line.split("=", 1)[1])  # 붙여넣기 때 섞인 공백·제어 문자 제거
            return key if "%" in key else urllib.parse.quote(key, safe="")
    raise SystemExit(".env에 FTC_BRAND_LIST_KEY가 없음")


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


def fetch_year(key, year):
    first = fetch_page(key, year, 1)
    total = int(first["totalCount"])
    items = list(first.get("items") or [])
    for page in range(2, (total + PAGE_SIZE - 1) // PAGE_SIZE + 1):
        items.extend(fetch_page(key, year, page).get("items") or [])
    out_path = RAW_DIR / f"ftc_brand_stats_{year}.csv"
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
