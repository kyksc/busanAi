"""KOSIS 주민등록 5세별 인구(DT_1B04005N) 2020-12·2021-12를 한 시도의 행정동까지 받아 부산 파일과 같은 형식으로 저장한다.

부산 파일(data/raw/KOSIS_인구5세별_행정동_202012_202112.csv)은 KOSIS 화면에서 내려받은 것이다. 같은 열·순서(시도 -> 구 -> 그 구의 동)로 만든다.
2022년부터는 전국 주민등록 파일(주민등록_성별연령별인구_행정동_*)에 이미 있다.
출력: data/raw/KOSIS_인구5세별_행정동_{시도}_202012_202112.csv (CP949)
실행: .venv/Scripts/python.exe scripts/fetch_kosis_population.py 서울
"""
import csv
import sys

from fetch_kosis import ROOT, api_error, call, dims_of, get_meta

ORG, TBL = "101", "DT_1B04005N"
PERIODS = ["202012", "202112"]
PERIOD_COL = {"202012": "2020.12 월", "202112": "2021.12 월"}
ITEMS = {"총인구수": "총인구수[명]", "남자인구수": "남자인구수[명]", "여자인구수": "여자인구수[명]"}


def main(city):
    dims = dims_of(get_meta(ORG, TBL))
    region_dim = next(o for o, xs in dims.items() if o != "ITEM" and any(city in x["ITM_NM"] for x in xs))
    age_dim = next(o for o in dims if o not in ("ITEM", region_dim))
    regions = dims[region_dim]
    root = next(x for x in regions if x["ITM_NM"].startswith(city))
    children = {}
    for x in regions:
        children.setdefault(x.get("UP_ITM_ID"), []).append(x)
    order = [root]  # 시도 -> 구 -> 그 구의 동 (KOSIS 화면 순서)
    for gu in children.get(root["ITM_ID"], []):
        order += [gu] + children.get(gu["ITM_ID"], [])
    items = [x for x in dims["ITEM"] if x["ITM_NM"] in ITEMS]
    ages = dims[age_dim]
    print(f"{root['ITM_NM']}: 구 {len(children.get(root['ITM_ID'], []))}개, 지역 {len(order)}개, 나이 {len(ages)}개", flush=True)

    vals = {}
    for i in range(0, len(order), 40):
        part = order[i:i + 40]
        res = call("Param/statisticsParameterData.do", method="getList", orgId=ORG, tblId=TBL, prdSe="M",
                   objL1="+".join(x["ITM_ID"] for x in part) + "+", objL2="ALL",
                   itmId="+".join(x["ITM_ID"] for x in items) + "+", startPrdDe=PERIODS[0], endPrdDe=PERIODS[-1])
        if api_error(res):
            sys.exit(f"KOSIS 오류: {res}")
        for r in res:
            vals[(r["C1"], r["C2"], r["ITM_ID"], r["PRD_DE"])] = r["DT"]
    out = ROOT / "data" / "raw" / f"KOSIS_인구5세별_행정동_{city}_202012_202112.csv"
    with open(out, "w", encoding="cp949", newline="") as f:
        w = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        w.writerow(["행정구역(동읍면)별", "5세별", "항목", "단위"] + [PERIOD_COL[p] for p in PERIODS])
        n = 0
        for reg in order:
            for age in ages:
                for it in items:
                    row = [vals.get((reg["ITM_ID"], age["ITM_ID"], it["ITM_ID"], p), "") for p in PERIODS]
                    if any(row):
                        w.writerow([reg["ITM_NM"].strip(), age["ITM_NM"].strip(), ITEMS[it["ITM_NM"]], "명"] + row)
                        n += 1
    print(f"저장: {out.name} ({n:,}행, 값 {len(vals):,}개)", flush=True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "서울")
