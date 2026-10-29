"""부산광역시 상권 점포이력현황(공공데이터포털 6260000/BusanCommercialHistoryService/getCommercialHistoryList)을 전부 받아 CSV로 저장한다.
열: 영업상태, 상호, 대분류, 중분류, 업종명, 도로명주소, 개업일(인허가일), 폐업일, 경도, 위도 (geom의 POINT(경도 위도)를 나눔).
인증키: .env FTC_BRAND_LIST_KEY (data.go.kr 계정 공통 키). 하루 호출 한도 1만 건, 1000건씩 받으면 약 340번.
출력: data/raw/busan_commercial_history.csv
상가정보 파일과 달리 점포 번호가 없고, 인허가 기반이라 개업일·폐업일이 직접 들어 있다.
"""
import csv
import json
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
URL = "https://apis.data.go.kr/6260000/BusanCommercialHistoryService/getCommercialHistoryList"
ROWS = 1000
FIELDS = [("trdstatenm", "영업상태"), ("bplcnm", "상호"), ("majornm", "대분류"), ("minornm", "중분류"), ("upjongnm", "업종명"),
          ("rdnwhladdr", "도로명주소"), ("apvpermymd", "개업일"), ("dcbymd", "폐업일")]


def load_key():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("FTC_BRAND_LIST_KEY="):
            return line.split("=", 1)[1].strip()
    raise SystemExit(".env에 FTC_BRAND_LIST_KEY가 없음")


def fetch(key, page):
    url = f"{URL}?serviceKey={key}&numOfRows={ROWS}&pageNo={page}&resultType=json"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=90) as r:
                body = json.loads(r.read().decode("utf-8"))["response"]["body"]
            items = body["items"]["item"] if body.get("items") else []
            return int(body["totalCount"]), (items if isinstance(items, list) else [items])
        except Exception:
            if attempt == 3:
                raise
            time.sleep(2 * (attempt + 1))


def main():
    key = load_key()
    total, first = fetch(key, 1)
    pages = (total + ROWS - 1) // ROWS
    print(f"총 {total:,}건, {pages}쪽", flush=True)
    rows = list(first)
    with ThreadPoolExecutor(max_workers=4) as ex:
        for n, (_, items) in enumerate(ex.map(lambda p: fetch(key, p), range(2, pages + 1)), 2):
            rows += items
            if n % 50 == 0:
                print(f"  {n}/{pages}쪽, 누적 {len(rows):,}건", flush=True)
    out = ROOT / "data" / "raw" / "busan_commercial_history.csv"
    pt = re.compile(r"POINT\(([-\d.]+) ([-\d.]+)\)")
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([k for _, k in FIELDS] + ["경도", "위도"])
        for r in rows:
            m = pt.search(r.get("geom") or "")
            w.writerow([(r.get(c) or "").strip() for c, _ in FIELDS] + (list(m.groups()) if m else ["", ""]))
    print(f"{len(rows):,}건 -> {out}")


if __name__ == "__main__":
    main()
