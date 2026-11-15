"""행정안전부 지방행정 인허가 API(공공데이터포털, 2026-01부터. LOCALDATA는 2026-04에 닫힘)로 한 시도의 인허가 전체 이력을 받는다.

API: https://apis.data.go.kr/1741000/{업종}/info  (업종 주소는 data/raw/_license_api_urls.json, 카탈로그 openapi.json에서 찾음)
  지역 필터는 개방자치단체코드(cond[OPN_ATMY_GRP_CD::EQ])뿐이라 구마다 받는다. 한 번에 100건까지
필요: .env SANGGA_API_KEY (업종별 활용신청 18건을 한 계정의 키, 2026-11-06 신청. FTC_BRAND_LIST_KEY는 다른 계정이라 안 됨)
응답에 폐업 업소 포함 (예: 종로구 일반음식점 영업 6,638 / 폐업 14,008). 인허가일자 LCPMT_YMD, 폐업일자 CLSBIZ_YMD,
  시설총규모 FCLT_TOTAL_SCL, 소재지면적 LCTN_AREA, 좌표 CRD_INFO_X/Y (EPSG:5174)
출력: data/raw/license_{시도 영문}/{분야}_{업종}.csv  (응답 필드 그대로), _done.txt (끝난 업종·구)
  부산 license/ 파일(LOCALDATA 열 이름)과 맞추는 변환은 응답을 확인한 뒤 따로 한다
일일 트래픽은 API마다 따로 센다. 끊겨도 다시 실행하면 끝난 업종·구는 건너뛴다
실행: .venv/Scripts/python.exe scripts/fetch_license_api.py 서울
"""
import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
URLS = json.loads((RAW / "_license_api_urls.json").read_text(encoding="utf-8"))
PAGE = 100
STATUSES = ["01", "02", "03", "04", "05"]
CITIES = {  # 시도: (폴더 접미사, 개방자치단체코드 = 구·군 + 시도 본청)
    "서울": ("seoul", [f"3{i:02d}0000" for i in range(25)] + ["6110000"]),
    "부산": ("busan", [f"3{i}0000" for i in range(25, 41)] + ["6260000"]),
}


def load_key():
    for line in open(ROOT / ".env", encoding="utf-8"):
        if line.startswith("SANGGA_API_KEY="):
            return line.split("=", 1)[1].strip()
    sys.exit(".env에 SANGGA_API_KEY가 없음")


def find(obj, test):
    """응답 JSON 안에서 조건에 맞는 첫 값을 찾는다 (형식이 문서에 없어 넓게 찾는다)."""
    if test(obj):
        return obj
    for v in obj.values() if isinstance(obj, dict) else obj if isinstance(obj, list) else []:
        r = find(v, test)
        if r is not None:
            return r
    return None


def fetch_page(key, url, code, page, status=None):
    params = {"serviceKey": key, "pageNo": page, "numOfRows": PAGE, "returnType": "json",
              "cond[OPN_ATMY_GRP_CD::EQ]": code}
    if status:
        params["cond[SALS_STTS_CD::EQ]"] = status
    q = urllib.parse.urlencode(params)
    for attempt in range(10):  # 서버가 가끔 504를 낸다 (2026-11-06 서울 일반음식점)
        try:
            with urllib.request.urlopen(f"{url}/info?{q}", timeout=90) as r:
                body = json.loads(r.read().decode("utf-8"))
            total = find(body, lambda o: isinstance(o, dict) and "totalCount" in o)
            items = find(body, lambda o: isinstance(o, list) and (not o or isinstance(o[0], dict)))
            return int((total or {}).get("totalCount", 0)), items or []
        except Exception as e:
            msg = str(e)
            if "403" in msg or "429" in msg or "LIMITED" in msg:
                raise SystemExit(f"{url} 키 미등록 또는 트래픽 초과: {msg}")
            if attempt == 9:
                raise
            time.sleep(min(60, 5 * (attempt + 1)))


def fetch_kind(key, name, codes, out_dir, done):
    url, path = URLS[name], out_dir / f"{name}.csv"
    rows, fields = [], []
    for code in codes:
        if f"{name}|{code}" in done:
            continue
        # 영업상태별로 나눠 받는다. 큰 구(일반음식점 1~2만 건)는 통째 조회가 60초를 넘겨 504가 난다 (2026-11-06)
        # 상태코드는 01 영업, 02 휴업, 03 폐업, 04 취소·말소, 05 기타뿐 (서울 18종 87만 건에서 확인)
        got, total = [], 0
        for status in STATUSES:
            n, items = fetch_page(key, url, code, 1, status)
            got += items
            total += n
            for page in range(2, (n + PAGE - 1) // PAGE + 1):
                got += fetch_page(key, url, code, page, status)[1]
        part = out_dir / "_parts" / f"{name}_{code}.json"
        part.parent.mkdir(parents=True, exist_ok=True)
        part.write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
        with open(out_dir / "_done.txt", "a", encoding="utf-8") as f:
            f.write(f"{name}|{code}\n")
        print(f"{name} {code}: {len(got):,} / {total:,}", flush=True)
    for part in sorted((out_dir / "_parts").glob(f"{name}_*.json")):
        for r in json.loads(part.read_text(encoding="utf-8")):
            rows.append(r)
            fields += [k for k in r if k not in fields]
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    return name, len(rows)


def main(city):
    suffix, codes = CITIES[city]
    out_dir = RAW / f"license_{suffix}"
    out_dir.mkdir(parents=True, exist_ok=True)
    done = set((out_dir / "_done.txt").read_text(encoding="utf-8").split()) if (out_dir / "_done.txt").exists() else set()
    key = load_key()
    with ThreadPoolExecutor(4) as pool:  # 업종마다 트래픽 한도가 따로라 업종 단위로 나눠 받는다
        for name, n in pool.map(lambda n: fetch_kind(key, n, codes, out_dir, done), URLS):
            print(f"저장: {name}.csv {n:,}행", flush=True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "서울")
