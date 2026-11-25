"""
국토부 건축HUB 건축물대장을 부산(또는 CITY 환경변수의 시도) 상가가 있는 법정동 전체에 대해 받는다.

  python scripts/fetch_building_register.py          표제부(getBrTitleInfo). 건물 동 하나가 한 행 (약 36만 행, 3,700회)
  python scripts/fetch_building_register.py floor    층별개요(getBrFlrOulnInfo). 건물 동의 층 하나가 한 행 (약 180만 행, 18,000회)
  python scripts/fetch_building_register.py permit   건축인허가 기본개요(getApBasisOulnInfo). 허가 한 건이 한 행. 허가일·착공일·사용승인일, 용도지역, 재개발구역
  python scripts/fetch_building_register.py demolish 건축인허가 철거멸실관리대장(getApDemolExtngMgmRgstInfo). 철거·멸실 한 건이 한 행. 철거일과 헐린 건물의 연면적·용도·구조

표제부·층별개요는 지금 한 장이라 T 이후 바뀐 자리를 모른다. 인허가·철거멸실은 날짜가 있어 T 시점으로 되돌리는 데 쓴다.
필요: 레포 루트 .env 에 SANGGA_API_KEY=<공공데이터포털 디코딩 키> (건축HUB_건축물대장정보, 건축HUB_건축인허가정보 서비스 활용신청 필요)
출력: data/raw/building/{표제부,층별개요,인허가기본개요,철거멸실}_{시도}.csv, data/raw/building/_done{,_floor,_permit,_demolish}{,_시도}.txt (끝난 법정동. 부산은 접미사 없음)
서울: CITY=서울 python scripts/fetch_building_register.py (먼저 extract_city_sangga.py 서울로 상가정보를 뽑아 둘 것)
일일 트래픽 10,000회는 오퍼레이션마다 따로 센다.

지번 없이 시군구코드 + 법정동코드로 조회하면 그 법정동 건물이 전부 나온다. 한 번에 100건까지라 페이지를 넘긴다.
개발계정 일일 트래픽은 10,000회. 중간에 끊겨도 다시 실행하면 끝난 법정동은 건너뛴다.
법정동 목록은 data/raw/상가(상권)정보_{시도}_*.csv 의 법정동코드 (2019-12 ~ 2026-06 합집합).
"""
import csv
import glob
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CITY = os.environ.get("CITY", "부산")
SUF = "" if CITY == "부산" else f"_{CITY}"
OUT_DIR = ROOT / "data" / "raw" / "building"
PAGE = 100
TITLE_FIELDS = ["mgmBldrgstPk", "platPlc", "newPlatPlc", "sigunguCd", "bjdongCd", "platGbCd", "bun", "ji", "bldNm", "dongNm",
          "regstrGbCdNm", "regstrKindCdNm", "mainAtchGbCdNm", "platArea", "archArea", "bcRat", "totArea", "vlRat",
          "strctCdNm", "mainPurpsCd", "mainPurpsCdNm", "etcPurps", "hhldCnt", "fmlyCnt", "hoCnt", "heit", "grndFlrCnt",
          "ugrndFlrCnt", "rideUseElvtCnt", "emgenUseElvtCnt", "atchBldCnt", "indrMechUtcnt", "oudrMechUtcnt",
          "indrAutoUtcnt", "oudrAutoUtcnt", "pmsDay", "stcnsDay", "useAprDay", "crtnDay"]
FLOOR_FIELDS = ["mgmBldrgstPk", "sigunguCd", "bjdongCd", "platGbCd", "bun", "ji", "bldNm", "dongNm", "mainAtchGbCdNm",
                "flrGbCdNm", "flrNo", "flrNoNm", "strctCdNm", "mainPurpsCd", "mainPurpsCdNm", "etcPurps", "area",
                "areaExctYn", "crtnDay"]
PERMIT_FIELDS = ["mgmPmsrgstPk", "platPlc", "sigunguCd", "bjdongCd", "platGbCd", "bun", "ji", "bldNm", "jimokCdNm",
                 "jiyukCdNm", "jiguCdNm", "guyukCdNm", "archGbCdNm", "platArea", "archArea", "bcRat", "totArea", "vlRat",
                 "mainBldCnt", "atchBldDongCnt", "mainPurpsCd", "mainPurpsCdNm", "hhldCnt", "hoCnt", "fmlyCnt",
                 "totPkngCnt", "stcnsSchedDay", "stcnsDelayDay", "realStcnsDay", "archPmsDay", "useAprDay", "crtnDay"]
DEMOLISH_FIELDS = ["mgmPmsrgstPk", "platPlc", "sigunguCd", "bjdongCd", "platGbCd", "bun", "ji", "bldNm",
                   "demolExtngGbCdNm", "demolStrtDay", "demolEndDay", "demolExtngDay", "totArea", "bldCnt",
                   "mainPurpsCd", "mainPurpsCdNm", "strctCdNm", "fmlyCnt", "hhldCnt", "hoCnt"]
REGISTER = "https://apis.data.go.kr/1613000/BldRgstHubService/"
PERMIT = "https://apis.data.go.kr/1613000/ArchPmsHubService/"
KINDS = {  # 이름: (엔드포인트, 출력 파일, 끝난 목록, 열)
    "title": (REGISTER + "getBrTitleInfo", f"표제부_{CITY}.csv", f"_done{SUF}.txt", TITLE_FIELDS),
    "floor": (REGISTER + "getBrFlrOulnInfo", f"층별개요_{CITY}.csv", f"_done_floor{SUF}.txt", FLOOR_FIELDS),
    "permit": (PERMIT + "getApBasisOulnInfo", f"인허가기본개요_{CITY}.csv", f"_done_permit{SUF}.txt", PERMIT_FIELDS),
    "demolish": (PERMIT + "getApDemolExtngMgmRgstInfo", f"철거멸실_{CITY}.csv", f"_done_demolish{SUF}.txt", DEMOLISH_FIELDS),
}
ENDPOINT, OUT_NAME, DONE_NAME, FIELDS = KINDS[sys.argv[1] if len(sys.argv) > 1 else "title"]
OUT = OUT_DIR / OUT_NAME
DONE = OUT_DIR / DONE_NAME


def load_key():
    for line in open(ROOT / ".env", encoding="utf-8"):
        if line.startswith("SANGGA_API_KEY="):
            return urllib.parse.quote(line.split("=", 1)[1].strip(), safe="")
    sys.exit(".env에 SANGGA_API_KEY가 없음")


def fetch_page(key, code, page):
    url = (f"{ENDPOINT}?serviceKey={key}&_type=json&sigunguCd={code[:5]}&bjdongCd={code[5:]}"
           f"&numOfRows={PAGE}&pageNo={page}")
    for attempt in range(10):  # 서버가 가끔 503·빈 응답을 낸다 (2026-11-06 서울 수집 중 두 번)
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                body = r.read().decode("utf-8")
            res = json.loads(body)["response"]
            if res["header"]["resultCode"] != "00":
                raise RuntimeError(res["header"])
            b = res["body"]
            items = b.get("items") or {}
            items = items.get("item", []) if isinstance(items, dict) else []
            return int(b.get("totalCount", 0)), items if isinstance(items, list) else [items]
        except Exception as e:  # 트래픽 초과면 멈춘다 (다음 날 이어서)
            if "LIMITED" in str(e) or "22" in str(e)[:40] or "429" in str(e):
                sys.exit(f"일일 트래픽 초과로 멈춤: {e}")
            if attempt == 9:
                raise
            time.sleep(min(60, 5 * (attempt + 1)))


def dong_codes():
    codes = set()
    for path in glob.glob(str(ROOT / "data" / "raw" / f"상가(상권)정보_{CITY}_*.csv")):
        with open(path, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                if r.get("법정동코드"):
                    codes.add(r["법정동코드"])
    return sorted(codes)


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    key = load_key()
    codes = dong_codes()
    done = set(DONE.read_text(encoding="utf-8").split()) if DONE.exists() else set()
    new_file = not OUT.exists()
    calls = 0
    with open(OUT, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        if new_file:
            w.writeheader()
        for i, code in enumerate(codes, 1):
            if code in done:
                continue
            total, items = fetch_page(key, code, 1)
            calls += 1
            rows = list(items)
            for page in range(2, (total + PAGE - 1) // PAGE + 1):
                rows += fetch_page(key, code, page)[1]
                calls += 1
            w.writerows(rows)
            f.flush()
            with open(DONE, "a", encoding="utf-8") as d:
                d.write(code + "\n")
            print(f"[{i}/{len(codes)}] {code} {len(rows)}행 / 총 {total} (호출 누적 {calls})", flush=True)


if __name__ == "__main__":
    main()
