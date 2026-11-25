"""
국토교통부 상업업무용 부동산 매매 실거래가(getRTMSDataSvcNrgTrade)를 부산 16개 구·군, 2018-01부터 지난달까지 받는다.

필요: 레포 루트 .env 에 SANGGA_API_KEY=<공공데이터포털 디코딩 키> (상업업무용 부동산 매매 실거래가 활용신청 필요)
출력: data/raw/rtms/상업업무용_매매_부산.csv (거래 한 건이 한 행), data/raw/rtms/_done.txt (끝난 구·월)

구·월 하나에 보통 수십 건이라 대부분 한 번에 끝난다 (16 x 약 100개월 = 1,700회 안팎). 일일 트래픽 10,000회.
지번은 앞자리만 공개된다("1***"). 그래서 점포 단위가 아니라 구 x 법정동(umdNm) x 연도 단위로 붙인다.
거래일(dealYear, dealMonth)이 있어서 관측 시점 T까지의 거래만 골라 쓸 수 있다.
"""
import csv
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "raw" / "rtms"
OUT = OUT_DIR / "상업업무용_매매_부산.csv"
DONE = OUT_DIR / "_done.txt"
ENDPOINT = "https://apis.data.go.kr/1613000/RTMSDataSvcNrgTrade/getRTMSDataSvcNrgTrade"
PAGE = 1000
LAWD = {"26110": "중구", "26140": "서구", "26170": "동구", "26200": "영도구", "26230": "부산진구", "26260": "동래구",
        "26290": "남구", "26320": "북구", "26350": "해운대구", "26380": "사하구", "26410": "금정구", "26440": "강서구",
        "26470": "연제구", "26500": "수영구", "26530": "사상구", "26710": "기장군"}
FIELDS = ["sggCd", "sggNm", "umdNm", "jibun", "dealYear", "dealMonth", "dealDay", "dealAmount", "buildingType",
          "buildingUse", "landUse", "buildingAr", "plottageAr", "floor", "buildYear", "dealingGbn", "cdealType",
          "cdealDay", "shareDealingType", "buyerGbn", "slerGbn"]


def load_key():
    for line in open(ROOT / ".env", encoding="utf-8"):
        if line.startswith("SANGGA_API_KEY="):
            return urllib.parse.quote(line.split("=", 1)[1].strip(), safe="")
    sys.exit(".env에 SANGGA_API_KEY가 없음")


def fetch_page(key, lawd, ym, page):
    url = f"{ENDPOINT}?serviceKey={key}&LAWD_CD={lawd}&DEAL_YMD={ym}&numOfRows={PAGE}&pageNo={page}"
    for attempt in range(5):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                root = ET.fromstring(r.read())
            code = root.findtext(".//resultCode")
            if code not in ("00", "000"):
                raise RuntimeError(f"{code} {root.findtext('.//resultMsg')}")
            items = [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("item")]
            return int(root.findtext(".//totalCount") or 0), items
        except Exception as e:  # 트래픽 초과면 멈춘다 (다음 날 이어서)
            if "LIMITED" in str(e) or str(e).startswith("22 "):
                sys.exit(f"일일 트래픽 초과로 멈춤: {e}")
            if attempt == 4:
                raise
            time.sleep(3 * (attempt + 1))


def months():
    today = date.today()
    y, m = 2018, 1
    while (y, m) < (today.year, today.month):
        yield f"{y}{m:02d}"
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    key = load_key()
    done = set(DONE.read_text(encoding="utf-8").split()) if DONE.exists() else set()
    new_file = not OUT.exists()
    jobs = [(lawd, ym) for ym in months() for lawd in LAWD]
    with open(OUT, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        if new_file:
            w.writeheader()
        for i, (lawd, ym) in enumerate(jobs, 1):
            if f"{lawd}_{ym}" in done:
                continue
            total, rows = fetch_page(key, lawd, ym, 1)
            for page in range(2, (total + PAGE - 1) // PAGE + 1):
                rows += fetch_page(key, lawd, ym, page)[1]
            w.writerows(rows)
            f.flush()
            with open(DONE, "a", encoding="utf-8") as d:
                d.write(f"{lawd}_{ym}\n")
            if i % 50 == 0 or i == len(jobs):
                print(f"[{i}/{len(jobs)}] {LAWD[lawd]} {ym} {len(rows)}건", flush=True)


if __name__ == "__main__":
    main()
