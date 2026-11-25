"""
공공데이터포털 표준데이터(standard.do)를 CSV로 받는다. 키·활용신청 없이 받을 수 있다.

  python scripts/fetch_std_data.py 15021148 school   전국초중등학교위치표준데이터 (설립일자·운영상태·위경도)

브라우저의 "CSV 다운로드" 버튼과 같은 경로다. /download/columList.json 으로 열 목록과 전체 건수를 받고,
/download/standard.json 을 1만 건씩 넘겨 받는다.
출력: data/raw/{폴더}/{표준데이터 이름}_{오늘}.csv (UTF-8, 전국)
"""
import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://www.data.go.kr/download/"
PER_PAGE = 10000


def get(path, params):
    url = BASE + path + "?" + urllib.parse.urlencode(params, doseq=True)
    for attempt in range(5):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            if attempt == 4:
                raise
            time.sleep(3 * (attempt + 1))


def main():
    pk, folder = sys.argv[1], sys.argv[2]
    head = get("columList.json", {"pk": pk, "ext": "CSV"})
    cols = head["columList"]
    t = head["tableVO"]
    out = ROOT / "data" / "raw" / folder / f"{head['fileName']}_{time.strftime('%Y%m%d')}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    total = head["totalCount"]
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([c["columNm"] for c in cols])
        n = 0
        for page in range(1, (total + PER_PAGE - 1) // PER_PAGE + 1):
            rows = get("standard.json", {"publicDataPk": pk, "colNmList": t["colNmList"], "totalCount": total,
                                         "svcTableNm": t["svcTableNm"], "perPage": PER_PAGE, "page": page})
            w.writerows([[r.get(c["columCode"], "") for c in cols] for r in rows])
            n += len(rows)
            print(f"{page}쪽 누적 {n:,} / {total:,}", flush=True)
    print(f"저장: {out}")


if __name__ == "__main__":
    main()
