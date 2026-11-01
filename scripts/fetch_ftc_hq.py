"""
공정위 가맹정보 "가맹본부 일반 정보 상세"(data.go.kr 15125450, FftcJnghdqrtrsGnrlDtl3_Service/getjnghdqrtrsGnlinfo2)를
기준년도별로 받아 data/raw/에 저장한다. 요청변수는 jngBizCrtraYr. 키·방식은 fetch_ftc_brand_stats.py와 같다.
응답: 가맹본부 단위 사업자 등록일, 법인 등록일, 브랜드 수, 계열사 수, 기업 규모, 개인·법인 구분, 소재지.
출력: data/raw/ftc_hq_{연도}.csv  (주소·전화번호 등 개인정보성 필드는 저장하지 않는다)
"""
import csv
import json
import time
import urllib.request

from fetch_ftc_brand_stats import PAGE_SIZE, RAW_DIR, load_key

ENDPOINT = "https://apis.data.go.kr/1130000/FftcJnghdqrtrsGnrlDtl3_Service/getjnghdqrtrsGnlinfo2"
YEARS = range(2018, 2026)  # 2018~2025 (2018·2025는 2026-10-14에 제공 확인)
FIELDS = ["jngBizCrtraYr", "jnghdqrtrsMnno", "jnghdqrtrsConmNm", "indvdlCorpSeCd", "bzmnRgsDate", "corpRgDate",
          "brandCnt", "affltsCnt", "entScaleNm", "areaNm"]


def fetch_page(key, year, page):
    url = f"{ENDPOINT}?serviceKey={key}&pageNo={page}&numOfRows={PAGE_SIZE}&resultType=json&jngBizCrtraYr={year}"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=90) as r:
                body = json.loads(r.read().decode("utf-8"))
            if body.get("resultCode") != "00":
                raise RuntimeError(body.get("resultMsg"))
            return body
        except Exception:
            if attempt == 3:
                raise
            time.sleep(3 * (attempt + 1))


def main():
    key = load_key()
    for year in YEARS:
        first = fetch_page(key, year, 1)
        total = int(first["totalCount"])
        items = list(first.get("items") or [])
        for page in range(2, (total + PAGE_SIZE - 1) // PAGE_SIZE + 1):
            items.extend(fetch_page(key, year, page).get("items") or [])
        out = RAW_DIR / f"ftc_hq_{year}.csv"
        with open(out, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(items)
        print(f"{year}: {len(items)}/{total}건 -> {out.name}", flush=True)


if __name__ == "__main__":
    main()
