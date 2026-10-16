"""상가업소 정보 API로 부산 전체 현재 스냅샷을 받아 날짜를 붙여 보관한다 (분기 파일이 과거 것은 구하기 어려워서, 지금부터 쌓는다).
API: https://apis.data.go.kr/B553077/api/open/sdsc2/storeListInDong?divId=adongCd&key=<행정동코드> (.env FTC_BRAND_LIST_KEY = 계정 공통 키)
행정동코드 목록은 가장 최근 상가정보 파일(data/raw/상가(상권)정보_부산_*.csv)에서 읽는다.
출력: data/raw/sangga_api/상가정보_API_부산_{YYYYMMDD}.csv (원본 파일과 같은 열). 매월 한 번 돌려 두면 월별 코호트를 만들 수 있다.
"""
import csv
import datetime
import glob
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://apis.data.go.kr/B553077/api/open/sdsc2/storeListInDong"
PAGE = 1000
COLUMNS = []  # 응답 머리말의 한글 열 이름 (항목은 같은 순서의 영문 키로 온다)


def load_key():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("FTC_BRAND_LIST_KEY="):
            return line.split("=", 1)[1].strip()
    raise SystemExit(".env에 FTC_BRAND_LIST_KEY가 없음")


def fetch(key, code, page):
    url = f"{BASE}?serviceKey={key}&type=json&divId=adongCd&key={code}&numOfRows={PAGE}&pageNo={page}"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=90) as r:
                d = json.loads(r.read().decode("utf-8"))
            body = d.get("body") or {}
            COLUMNS[:] = COLUMNS or (d.get("header") or {}).get("columns", [])
            return int(body.get("totalCount") or 0), body.get("items") or []
        except Exception:
            if attempt == 3:
                raise
            time.sleep(2 * (attempt + 1))


def dong_codes():
    latest = sorted(glob.glob(str(ROOT / "data" / "raw" / "상가(상권)정보_부산_*.csv")))[-1]
    with open(latest, encoding="utf-8-sig", newline="") as f:
        return sorted({r["행정동코드"] for r in csv.DictReader(f) if r["행정동코드"]})


def one_dong(args):
    key, code = args
    total, items = fetch(key, code, 1)
    for page in range(2, (total + PAGE - 1) // PAGE + 1):
        items += fetch(key, code, page)[1]
    return code, total, items


def main():
    key = load_key()
    codes = dong_codes()
    if len(sys.argv) > 1:
        codes = codes[: int(sys.argv[1])]  # 시험용으로 일부만
    rows, empty = [], 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        for i, (code, total, items) in enumerate(ex.map(one_dong, [(key, c) for c in codes]), 1):
            rows += items
            empty += total == 0
            if i % 25 == 0:
                print(f"  {i}/{len(codes)}개 행정동, 누적 {len(rows):,}건", flush=True)
    out_dir = ROOT / "data" / "raw" / "sangga_api"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"상가정보_API_부산_{datetime.date.today():%Y%m%d}.csv"
    keys = list(dict.fromkeys(c for r in rows for c in r))
    cols = COLUMNS if len(COLUMNS) == len(keys) else keys  # 원본 파일과 같은 한글 열 이름으로 저장
    rows = [dict(zip(cols, [r.get(k, "") for k in keys])) for r in rows]
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows):,}건 ({len(codes)}개 행정동, 점포 없음 {empty}) -> {out}")


if __name__ == "__main__":
    main()
