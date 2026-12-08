"""부산시 행정동 업종(대) 소비매출 (카드 승인 기준, 월별 일평균) API 전체를 받아 data/raw/busan_dong_sales_biz.csv에 저장한다.
API: https://apis.data.go.kr/6260000/DongSalesBizService/getDongSalesBiz (.env FTC_BRAND_LIST_KEY = data.go.kr 계정 공통 인증키)
열: stdYm(기준월), hcode(행정동코드 10자리), hname, ryLNm(업종 대분류), avgAmt(일평균 매출액), avgCnt(일평균 건수)
기존 mobility_features.py는 2023년 한 장짜리 xlsx를 쓴다. 이 API로 월별 이력 전체를 받는다 (시점별 매출 피처 후보).
"""
import csv
import json
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "raw" / "busan_dong_sales_biz.csv"
ENDPOINT = "https://apis.data.go.kr/6260000/DongSalesBizService/getDongSalesBiz"
PAGE = 1000
COLS = ["stdYm", "hcode", "hname", "ryLNm", "avgAmt", "avgCnt"]


def load_key():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("FTC_BRAND_LIST_KEY="):
            return line.split("=", 1)[1].strip()
    raise SystemExit(".env에 FTC_BRAND_LIST_KEY가 없음")


def fetch_page(key, page):
    url = f"{ENDPOINT}?serviceKey={key}&pageNo={page}&numOfRows={PAGE}&resultType=json"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=90) as r:
                body = json.loads(r.read().decode("utf-8"))["response"]["body"]
            items = body["items"]
            return int(body["totalCount"]), (items["item"] if isinstance(items, dict) else items)
        except Exception as e:
            if attempt == 3:
                raise
            time.sleep(2 * (attempt + 1))


def main():
    key = load_key()
    total, rows = fetch_page(key, 1)
    for page in range(2, (total + PAGE - 1) // PAGE + 1):
        rows += fetch_page(key, page)[1]
    with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows({c: r.get(c, "") for c in COLS} for r in rows)
    months = sorted({r["stdYm"] for r in rows})
    print(f"{len(rows):,}/{total:,}행 -> {OUT}")
    print(f"기준월 {months[0]} ~ {months[-1]} ({len(months)}개월), 행정동 {len({r['hcode'] for r in rows})}개, 업종 {sorted({r['ryLNm'] for r in rows})}")


if __name__ == "__main__":
    main()
