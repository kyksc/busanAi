"""공정위 가맹정보 API 3종 추가 수집 (2026-10-14 승인분). 키는 .env FTC_BRAND_LIST_KEY (계정 공통).
 1) 브랜드 업종별 가맹점·직영점 분포 통계 (전국 집계표, 연도당 10행 안팎)
    FftcBrandIndutyDropFrcsStatsService/getBrandIndutyFrcsStats, getBrandIndutyDropStats (요청변수 yr)
    -> data/raw/ftc_indutydist_frcs.csv, ftc_indutydist_drop.csv
 2) 브랜드 가맹점 사업자 부담금 (브랜드 1개당 호출 1번: 요청변수 jngBizCrtraYr + brandMnno)
    FftcBrandFrcsAlotmInfo2_Service/getbrandFrcsbzmnAlotminfo
    우리 업종과 관련된 FTC 중분류(커피·치킨·편의점·이미용·패스트푸드·제과제빵·음료·분식·피자)의 브랜드만, 2024·2025년.
    -> data/raw/ftc_burden_{연도}.csv
사용: python fetch_ftc_misc.py [dist|burden]
"""
import csv
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
DIST = "https://apis.data.go.kr/1130000/FftcBrandIndutyDropFrcsStatsService"
BURDEN = "https://apis.data.go.kr/1130000/FftcBrandFrcsAlotmInfo2_Service/getbrandFrcsbzmnAlotminfo"
RELATED = {"커피", "치킨", "편의점", "이미용", "패스트푸드", "제과제빵", "음료 (커피 외)", "분식", "피자", "아이스크림/빙수 "}


def load_key():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("FTC_BRAND_LIST_KEY="):
            return line.split("=", 1)[1].strip()
    raise SystemExit(".env에 FTC_BRAND_LIST_KEY가 없음")


def get(url, tries=4):
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            if attempt == tries - 1:
                return None
            time.sleep(3 * (attempt + 1))


def write(path, rows):
    cols = list(dict.fromkeys(c for r in rows for c in r))
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def dist(key):
    for name, op in (("frcs", "getBrandIndutyFrcsStats"), ("drop", "getBrandIndutyDropStats")):
        rows = []
        for year in range(2018, 2026):
            d = get(f"{DIST}/{op}?serviceKey={key}&pageNo=1&numOfRows=1000&resultType=json&yr={year}")
            rows += (d or {}).get("items") or []
        write(RAW / f"ftc_indutydist_{name}.csv", rows)
        print(f"{name}: {len(rows)}행")


def burden(key):
    from concurrent.futures import ThreadPoolExecutor
    for year in (2024, 2025):
        brands = [r for r in csv.DictReader(open(RAW / f"ftc_brands_{year}.csv", encoding="utf-8-sig")) if r["indutyMlsfcNm"] in RELATED]

        def one(b):
            d = get(f"{BURDEN}?serviceKey={key}&pageNo=1&numOfRows=5&resultType=json&jngBizCrtraYr={year}&brandMnno={b['brandMnno']}", tries=3)
            return None if d is None else (d.get("items") or [])

        rows, failed = [], 0
        with ThreadPoolExecutor(max_workers=8) as ex:  # 호출 한 번이 수 초 걸려서 병렬로 받는다
            for i, items in enumerate(ex.map(one, brands), 1):
                if items is None:
                    failed += 1
                else:
                    rows += items
                if i % 200 == 0:
                    print(f"  {year}: {i}/{len(brands)} (실패 {failed})", flush=True)
        write(RAW / f"ftc_burden_{year}.csv", rows)
        print(f"{year}: 브랜드 {len(brands)}개 중 {len(rows)}행, 실패 {failed}", flush=True)


if __name__ == "__main__":
    key = load_key()
    mode = sys.argv[1] if len(sys.argv) > 1 else "dist"
    dist(key) if mode == "dist" else burden(key)
