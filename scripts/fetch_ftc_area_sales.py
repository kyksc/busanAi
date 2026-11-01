"""공정위 가맹정보 지역별 업종별 평균 매출액 현황 (시도 단위)를 2018~2025년 받아 data/raw/ftc_area_avg_sales_{외식|도소매|서비스}.csv에 저장한다.
API: https://apis.data.go.kr/1130000/FftcAreaIndutyAvrStatsService/ (.env FTC_BRAND_LIST_KEY = 계정 공통 인증키, 요청변수 yr)
  getAreaIndutyAvrOutStats(외식), getAreaIndutyAvrWhrtStats(도소매), getAreaIndutyAvrSrvcStats(서비스)
값: 시도(areaNm) x 업종 중분류 x 연도의 가맹점 수(frcsCnt)와 면적단위 평균매출액(arUnitAvrgSlsAmt, 천원). 동 단위가 아니다.
"""
import csv
import json
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://apis.data.go.kr/1130000/FftcAreaIndutyAvrStatsService"
OPS = {"외식": "getAreaIndutyAvrOutStats", "도소매": "getAreaIndutyAvrWhrtStats", "서비스": "getAreaIndutyAvrSrvcStats"}
YEARS = range(2018, 2026)
PAGE = 1000


def load_key():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("FTC_BRAND_LIST_KEY="):
            return line.split("=", 1)[1].strip()
    raise SystemExit(".env에 FTC_BRAND_LIST_KEY가 없음")


def fetch(key, op, year, page):
    url = f"{BASE}/{op}?serviceKey={key}&pageNo={page}&numOfRows={PAGE}&resultType=json&yr={year}"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r:
                d = json.loads(r.read().decode("utf-8"))
            if d.get("resultCode") != "00":
                raise RuntimeError(d.get("resultMsg"))
            return d["totalCount"], d.get("items") or []
        except Exception:
            if attempt == 3:
                raise
            time.sleep(2 * (attempt + 1))


def main():
    key = load_key()
    for kind, op in OPS.items():
        rows = []
        for year in YEARS:
            total, items = fetch(key, op, year, 1)
            for page in range(2, (total + PAGE - 1) // PAGE + 1):
                items += fetch(key, op, year, page)[1]
            rows += items
            print(f"  {kind} {year}: {len(items)}/{total}건")
        cols = list(dict.fromkeys(c for r in rows for c in r))
        out = ROOT / "data" / "raw" / f"ftc_area_avg_sales_{kind}.csv"
        with open(out, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
        print(f"{kind}: {len(rows):,}행 -> {out.name}")


if __name__ == "__main__":
    main()
