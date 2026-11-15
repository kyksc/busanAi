"""
KOSIS OpenAPI로 상권 분석에 쓸 만한 통계표를 찾아 부산 부분만 받는다.

필요: 레포 루트 .env 에 KOSIS_API_KEY=<인증키> (kosis.kr/openapi 활용신청)

단계 (순서대로 실행, 각 단계는 앞 단계 결과를 읽는다. 받은 파일은 건너뛰므로 다시 돌려도 된다)
  python fetch_kosis.py search   키워드 검색 -> data/raw/kosis/_candidates.csv
  python fetch_kosis.py meta     후보 표의 항목·기간 메타 -> data/raw/kosis/_meta/*.json, _tables.csv
  python fetch_kosis.py fetch    고른 표의 데이터 -> data/raw/kosis/{분류}/{기관}_{표ID}_{표이름}.csv, _manifest.csv

고르는 규칙 (_tables.csv의 select 열)
  - 지역 분류에 '부산'이 있는 표: 부산과 그 아래(구·군, 읍면동) + 전국 행만 받는다
  - 지역 분류가 없는 전국 표: 업종·경기 키워드(NATIONAL_OK)로 찾은 것만 받는다
  - 마지막 시점이 MIN_END_YEAR 이전인 표는 뺀다 (폐지된 옛 표)
기간은 표가 가진 주기 중 가장 촘촘한 것(월 > 분기 > 반기 > 년) 하나만, START_YEAR부터 받는다.
API는 한 번에 40,000셀까지라 기간·분류를 나눠 여러 번 부른다.
"""
import csv
import json
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "raw" / "kosis"
META_DIR = OUT_DIR / "_meta"
BASE = "https://kosis.kr/openapi"
START_YEAR = 2018  # 모델 학습 시점(2019~)의 1년 전부터
MIN_END_YEAR = 2019
CELL_LIMIT = 40000
URL_BUDGET = 3000  # 분류 항목 목록에 쓸 URL 길이 (한도 4,000바이트에서 키·변수 몫을 뺌)
SLEEP = 0.3
WORKERS = 3  # 표 3개를 동시에 받는다 (큰 호출은 한 번에 5~17초)

# 분류 -> 검색어. 넓게 잡고 meta 단계에서 부산 유무로 거른다.
KEYWORDS = {
    "인구": ["주민등록인구", "읍면동 인구", "읍면동별 세대", "세대원수별 세대수", "1인가구", "인구이동",
           "전입 전출", "외국인주민", "인구총조사 가구", "인구총조사 읍면동", "추계인구 시군구", "고령인구",
           "생활인구", "주간인구", "통근 통학"],
    "사업체": ["전국사업체조사", "사업체수 종사자수 시군구", "산업별 사업체수", "기업생멸", "신생기업 생존율",
            "소멸기업", "활동기업", "소상공인", "소상공인실태조사", "자영업", "프랜차이즈", "가맹점",
            "서비스업조사", "도소매업조사", "숙박음식점업", "음식점업", "외식업", "커피전문점", "치킨",
            "미용업", "편의점", "생활밀접업종", "생활업종", "사업자 현황", "신규사업자", "폐업자", "가동사업자",
            "개인사업자", "창업기업", "경제총조사"],
    "경기": ["서비스업생산지수", "소매판매액지수", "소비자물가지수 지역", "외식 물가", "품목별 소비자물가",
           "카드 승인", "카드 사용", "지역내총생산", "시군구 지역내총생산", "가계소비", "소비지출",
           "외식비", "배달음식", "온라인쇼핑"],
    "고용소득": ["지역별고용조사", "시군구 고용률", "비임금근로자", "종사상지위", "경제활동인구 시도",
             "시군구 취업자", "근로소득 시군구", "종합소득 시군구", "가구소득", "최저임금"],
    "부동산": ["상업용부동산", "공실률", "상가 임대료", "임대동향", "주택매매가격지수", "아파트 실거래",
            "주택 거래", "지가변동률", "건축허가", "건축물 현황"],
    "생활": ["관광객", "외래관광객", "대학생 수", "학교 학생수", "사설학원", "의료기관 시군구", "자동차등록",
           "도시철도 수송", "버스 이용", "부산 사회조사", "부산 통계"],
}
# 지역 구분 없는 전국 표라도 받을 분류 (업종 경기·업종 실태는 전국 값도 쓸모가 있다)
NATIONAL_OK = {"사업체", "경기"}
# 검색이 느슨해서 메타를 부르기 전에 기관·경로·제목으로 먼저 거른다 (부산 외 지자체 자체 통계, 무관한 주제)
ORGS = {"국가데이터처", "중소벤처기업부", "문화체육관광부", "행정안전부", "농림축산식품부", "국세청", "한국부동산원",
        "고용노동부", "국토교통부", "산업통상부", "한국은행", "공정거래위원회", "소상공인시장진흥공단", "신용보증기금",
        "한국철도공사", "국민연금공단", "중소기업중앙회", "(사)한국여신전문금융업협회", "(재)한국청년기업가정신재단",
        "한국문화관광연구원", "한국교육개발원"}
PATH_EXCLUDE = re.compile(
    "국제기구별|국제통계연감|아주지역|국제수지|국제인구이동|농림|광업ㆍ제조업|과학ㆍ기술|장애인|통계인력|이민자|생활시간|"
    "문화예술|체육|공연예술|콘텐츠|산학|진로교육|특수교육|유아교육|중견기업|지방공기업|공무원|전자정부|주소정보|기계설비|"
    "한식산업|가공식품|종자|귀농|말산업|농업법인|농촌|기술통계|엔지니어링|이러닝|바이오|뿌리|디자인|자동차부품|소재|"
    "산업기술인력|경제자유구역|노동조합|산재|기간제|일·가정|벤처|소모성|국민여가|도서관|문화다양성|임대주택|주택이외|"
    "도시정비|지방세|생애단계|가계금융|가계동향|사회조사|하도급|생명표|사망원인|어가경제|농가경제|노후보장|항만|"
    "국민대차대조표|기업활동조사|연금통계|신혼부부")
TITLE_EXCLUDE = re.compile("장애|여성|북한|청소년|아동|노인|학대|범죄|수출|수입|연구개발|기술|특허|에너지|탄소|환경|"
                           "어업|농업|임업|축산|수산|광업|제조업")


def prefilter(c):
    if c["end"][:4] < str(MIN_END_YEAR):
        return f"끝 시점 {c['end']}"
    if c["org_nm"] not in ORGS and not c["org_nm"].startswith("부산"):
        return "기관 제외"
    if PATH_EXCLUDE.search(c["path"]) or TITLE_EXCLUDE.search(c["tbl_nm"]):
        return "주제 제외"
    return ""
TOTAL_NAMES = {"전국", "전국(계)", "계", "합계", "총계", "전체"}
DROP_COLS = {"TBL_NM", "TBL_ID", "ORG_ID", "PRD_SE", "LST_CHN_DE"}
PRD_ORDER = ["M", "Q", "H", "Y", "F"]
PRD_CODE = {"월": "M", "분기": "Q", "반기": "H", "년": "Y", "2년": "F", "3년": "F", "5년": "F"}  # F = 여러 해 주기 (총조사)


def load_key():
    for line in open(ROOT / ".env", encoding="utf-8"):
        if line.startswith("KOSIS_API_KEY="):
            return line.split("=", 1)[1].strip()
    sys.exit(".env에 KOSIS_API_KEY가 없음")


KEY = load_key()


def call(path, **params):
    params = {"apiKey": KEY, "format": "json", "jsonVD": "Y", **params}
    url = f"{BASE}/{path}?" + urllib.parse.urlencode(params, safe="+")
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                body = r.read().decode("utf-8")
            time.sleep(SLEEP)
            return json.loads(body)
        except Exception as e:  # 네트워크 오류·잘린 응답은 다시 시도
            if attempt == 3:
                raise
            print(f"    재시도 {attempt + 1}: {e}")
            time.sleep(3 * (attempt + 1))


def api_error(res):
    return res.get("err") if isinstance(res, dict) else None


# ---------------------------------------------------------------- search
def search():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    found = {}
    for group, words in KEYWORDS.items():
        for word in words:
            n = 0
            for start in range(1, 501, 100):
                res = call("statisticsSearch.do", method="getList", searchNm=word,
                           startCount=start, resultCount=100)
                if api_error(res) or not res:
                    break
                for r in res:
                    key = (r["ORG_ID"], r["TBL_ID"])
                    row = found.setdefault(key, {
                        "org_id": r["ORG_ID"], "org_nm": r["ORG_NM"], "tbl_id": r["TBL_ID"],
                        "tbl_nm": r["TBL_NM"], "stat_nm": r.get("STAT_NM", ""),
                        "path": r.get("MT_ATITLE", ""), "start": r.get("STRT_PRD_DE", ""),
                        "end": r.get("END_PRD_DE", ""), "groups": set(), "words": set()})
                    row["groups"].add(group)
                    row["words"].add(word)
                n += len(res)
                if len(res) < 100:
                    break
            print(f"[{group}] {word}: {n}건 (누적 {len(found)})")
    with open(OUT_DIR / "_candidates.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["org_id", "org_nm", "tbl_id", "tbl_nm", "stat_nm", "path",
                                          "start", "end", "groups", "words"])
        w.writeheader()
        for row in found.values():
            w.writerow({**row, "groups": "|".join(sorted(row["groups"])), "words": "|".join(sorted(row["words"]))})
    print(f"후보 {len(found)}개 -> {OUT_DIR / '_candidates.csv'}")


# ---------------------------------------------------------------- meta
def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def get_meta(org, tbl):
    path = META_DIR / f"{org}_{tbl}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    itm = call("statisticsData.do", method="getMeta", type="ITM", orgId=org, tblId=tbl)
    prd = call("statisticsData.do", method="getMeta", type="PRD", orgId=org, tblId=tbl)
    meta = {"itm": itm if isinstance(itm, list) else [], "prd": prd if isinstance(prd, list) else [],
            "err": api_error(itm) or api_error(prd)}
    path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return meta


def dims_of(meta):
    """분류별 항목 목록 {OBJ_ID: [item, ...]} (ITEM 포함), 분류 순서는 OBJ_ID_SN."""
    dims = {}
    for x in meta["itm"]:
        dims.setdefault(x["OBJ_ID"], []).append(x)
    return dims


def busan_items(items):
    """지역 분류에서 부산 노드와 그 아래 전부 + 전국 합계(비교용). 부산이 없으면 None."""
    roots = [x["ITM_ID"] for x in items if "부산" in x["ITM_NM"]]
    if not roots:
        return None
    children = {}
    for x in items:
        children.setdefault(x.get("UP_ITM_ID"), []).append(x["ITM_ID"])
    keep, stack = set(), list(roots)
    while stack:
        i = stack.pop()
        if i in keep:
            continue
        keep.add(i)
        stack.extend(children.get(i, []))
    keep |= {x["ITM_ID"] for x in items if x["ITM_NM"].strip() in TOTAL_NAMES}
    return [x["ITM_ID"] for x in items if x["ITM_ID"] in keep]


def norm_prd(s):
    """메타의 시점 표기를 API 형식으로: '2012.07' -> '201207', '2013 1/4' -> '201301', '2013 2/2' -> '201302'."""
    m = re.match(r"(\d{4})\s*(\d)/\d", s.strip())
    return f"{m.group(1)}{int(m.group(2)):02d}" if m else s.replace(".", "").strip()


def periods_of(meta):
    """가장 촘촘한 주기 하나와 그 시작·끝 (YYYYMM 등 API 형식)."""
    by_code = {}
    for p in meta["prd"]:
        code = PRD_CODE.get(p.get("PRD_SE", "").strip())
        if code:
            by_code[code] = (norm_prd(p["STRT_PRD_DE"]), norm_prd(p["END_PRD_DE"]))
    for code in PRD_ORDER:
        if code in by_code:
            return code, *by_code[code]
    return None, "", ""


def meta_all():
    META_DIR.mkdir(parents=True, exist_ok=True)
    cands = read_csv(OUT_DIR / "_candidates.csv")
    rows = []
    for i, c in enumerate(cands, 1):
        skip = prefilter(c)
        if skip:
            rows.append({**c, "select": "N", "why": skip})
            continue
        meta = get_meta(c["org_id"], c["tbl_id"])
        dims = dims_of(meta)
        region_dim, region_n, busan_n, busan_depth = "", 0, 0, 0
        for obj, items in dims.items():
            if obj == "ITEM":
                continue
            keep = busan_items(items)
            if keep:
                region_dim, region_n, busan_n = obj, len(items), len(keep)
                lv = {x["ITM_ID"]: x for x in items}
                # 부산 아래 몇 단계까지 있나 (1 = 부산만, 2 = 구·군, 3 = 읍면동)
                def depth(iid, d=0):
                    up = lv[iid].get("UP_ITM_ID")
                    return d if not up or up not in lv else depth(up, d + 1)
                root_depth = min(depth(x["ITM_ID"]) for x in items if "부산" in x["ITM_NM"])
                busan_depth = max(depth(k) for k in keep) - root_depth + 1
                break
        prd, start, end = periods_of(meta)
        end_year = int(end[:4]) if end[:4].isdigit() else 0
        groups = set(c["groups"].split("|"))
        if meta["err"] or not prd:
            select, why = "N", f"메타 없음({meta['err'] or '주기 없음'})"
        elif end_year < MIN_END_YEAR:
            select, why = "N", f"끝 시점 {end}"
        elif region_dim:
            select, why = "Y", "부산 있음"
        elif not any(o != "ITEM" and any(k in o_nm for k in ("시도", "지역", "행정구역", "시군구"))
                     for o, o_nm in ((o, v[0].get("OBJ_NM", "")) for o, v in dims.items())) \
                and groups & NATIONAL_OK:
            select, why = "Y", "전국 업종·경기"
        else:
            select, why = "N", "부산 없음"
        cells = 1
        for obj, items in dims.items():
            cells *= busan_n if obj == region_dim else len(items)
        rows.append({**c, "select": select, "why": why, "prd": prd, "prd_start": start, "prd_end": end,
                     "region_dim": region_dim, "region_items": region_n, "busan_items": busan_n,
                     "busan_depth": busan_depth, "dims": " x ".join(f"{o}:{len(v)}" for o, v in dims.items()),
                     "cells_per_period": cells})
        if i % 50 == 0:
            print(f"  메타 {i}/{len(cands)}")
    fields = max((list(r.keys()) for r in rows), key=len)
    with open(OUT_DIR / "_tables.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, restval="")
        w.writeheader()
        w.writerows(rows)
    sel = [r for r in rows if r["select"] == "Y"]
    print(f"표 {len(rows)}개 중 선택 {len(sel)}개 -> {OUT_DIR / '_tables.csv'}")


# ---------------------------------------------------------------- fetch
def period_list(prd, start, end):
    s, e = max(start, str(START_YEAR) + ("01" if len(start) > 4 else "")), end
    out = []
    if prd in ("Y", "F"):
        out = [str(y) for y in range(int(s[:4]), int(e[:4]) + 1)]
    elif prd in ("M", "Q", "H"):
        step = {"M": 12, "Q": 4, "H": 2}[prd]
        y, k = int(s[:4]), int(s[4:] or 1)
        while (y, k) <= (int(e[:4]), int(e[4:] or step)):
            out.append(f"{y}{k:02d}")
            k += 1
            if k > step:
                y, k = y + 1, 1
    return out


def chunks(seq, n):
    return [seq[i:i + n] for i in range(0, len(seq), n)]


def fetch_one(t, meta):
    dims = dims_of(meta)
    order = sorted([o for o in dims if o != "ITEM"],
                   key=lambda o: int(dims[o][0].get("OBJ_ID_SN") or 0))
    full = {o: [x["ITM_ID"] for x in dims[o]] for o in order}
    # 부산이 있는 분류는 모두 좁힌다 (전출지·전입지처럼 지역 분류가 둘인 표)
    sel = {o: busan_items(dims[o]) or full[o] for o in order}
    items = [x["ITM_ID"] for x in dims.get("ITEM", [])]
    periods = period_list(t["prd"], t["prd_start"], t["prd_end"])
    if not periods or not items:
        return [], "기간·항목 없음"

    # 셀 수가 한도 아래가 될 때까지 가장 큰 분류부터 쪼갠다 (기간은 마지막에 맞춤)
    parts = {o: [sel[o]] for o in order}
    parts["ITEM"] = [items]
    def per_call():
        n = 1
        for o in parts:
            n *= max(len(p) for p in parts[o])
        return n
    def url_len():  # API는 URL 4,000바이트까지 (ALL로 보내는 분류는 짧다)
        return sum(max(len("+".join(p)) for p in parts[o]) for o in parts
                   if not (len(parts[o]) == 1 and o in full and parts[o][0] == full[o]))
    while per_call() > CELL_LIMIT or url_len() > URL_BUDGET:
        if per_call() > CELL_LIMIT:
            big = max(parts, key=lambda o: max(len(p) for p in parts[o]))
        else:
            big = max(parts, key=lambda o: max(len("+".join(p)) for p in parts[o]))
        cur = max(len(p) for p in parts[big])
        if cur == 1:
            break
        flat = [i for p in parts[big] for i in p]
        parts[big] = chunks(flat, (cur + 1) // 2)
    prd_n = max(1, CELL_LIMIT // per_call())
    prd_parts = chunks(periods, prd_n)

    # objL 번호는 분류 번호(OBJ_ID_SN)를 따른다. 메타에 없는 번호(값이 하나뿐인 숨은 분류)는 ALL로 채운다
    sns = [int(dims[o][0].get("OBJ_ID_SN") or 0) for o in order]
    pos = sns if all(sns) and max(sns) <= 8 and len(set(sns)) == len(sns) else list(range(1, len(order) + 1))
    combos = [[]]
    for o in order + ["ITEM"]:
        combos = [c + [(o, p)] for c in combos for p in parts[o]]
    rows, errs = [], set()
    for combo in combos:
        q = {"method": "getList", "orgId": t["org_id"], "tblId": t["tbl_id"], "prdSe": t["prd"]}
        for n in range(1, max(pos, default=0) + 1):
            q[f"objL{n}"] = "ALL"
        for n, (o, p) in zip(pos, combo[:-1]):
            q[f"objL{n}"] = "ALL" if p == full[o] else "+".join(p) + "+"  # 다 고를 때는 ALL (URL 길이)
        q["itmId"] = "+".join(combo[-1][1]) + "+"
        for pp in prd_parts:
            res = call("Param/statisticsParameterData.do", **q, startPrdDe=pp[0], endPrdDe=pp[-1])
            err = api_error(res)
            if err:
                if err != "30":  # 30 = 결과 없음 (부산 값이 없는 조합)
                    errs.add(f"{err}:{res.get('errMsg', '')}")
                continue
            rows.extend(res)
    return rows, "; ".join(sorted(errs))


def safe_name(s):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", s).strip("_")[:60]


def fetch_table(t, out):
    group = out.parent.name
    meta = get_meta(t["org_id"], t["tbl_id"])
    try:
        rows, err = fetch_one(t, meta)
    except Exception as e:
        rows, err = [], f"예외: {e}"
    if rows:
        out.parent.mkdir(parents=True, exist_ok=True)
        cols = []
        for r in rows:  # 영문 이름과 파일 이름에 이미 있는 값은 뺀다
            cols += [k for k in r if k not in cols and not k.endswith("_ENG") and k not in DROP_COLS]
        with open(out, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
    prds = sorted({r.get("PRD_DE", "") for r in rows})
    return {"group": group, "org_id": t["org_id"], "org_nm": t["org_nm"], "tbl_id": t["tbl_id"],
            "tbl_nm": t["tbl_nm"], "path": t["path"], "why": t["why"], "prd": t["prd"],
            "got_start": prds[0] if prds else "", "got_end": prds[-1] if prds else "",
            "rows": len(rows), "busan_depth": t["busan_depth"],
            "file": str(out.relative_to(ROOT)) if rows else "", "error": err}


def fetch():
    tables = [t for t in read_csv(OUT_DIR / "_tables.csv") if t["select"] == "Y"]
    only = set(sys.argv[2:])  # 표ID를 주면 그것만 (이미 받았어도 다시)
    if only:
        tables = [t for t in tables if t["tbl_id"] in only]
    man_path = OUT_DIR / "_manifest.csv"
    done = {r["tbl_id"]: r for r in read_csv(man_path)} if man_path.exists() else {}
    todo = [t for t in tables if only or t["tbl_id"] not in done or done[t["tbl_id"]]["rows"] in ("0", 0)]
    print(f"받을 표 {len(todo)}개 (이미 받은 표 {len(done)}개)")
    lock = threading.Lock()

    def work(t):
        group = t["groups"].split("|")[0]
        out = OUT_DIR / group / f"{t['org_id']}_{t['tbl_id']}_{safe_name(t['tbl_nm'])}.csv"
        t0 = time.time()
        row = fetch_table(t, out)
        with lock:
            done[t["tbl_id"]] = row
            print(f"[{len(done)}] {t['tbl_id']} {t['tbl_nm'][:40]} ({t['prd']}) {row['rows']}행 "
                  f"{time.time() - t0:.0f}s {row['error']}", flush=True)
            with open(man_path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(row.keys()))
                w.writeheader()
                w.writerows(done.values())

    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(work, todo))


if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else ""
    {"search": search, "meta": meta_all, "fetch": fetch}.get(step, lambda: sys.exit(__doc__))()
