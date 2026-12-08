"""브랜드 비교 데이터: 창업자가 "이 브랜드는 믿을 만한가"를 볼 수 있게 공정위 가맹점 통계를 업종별 브랜드 표로 만든다.
입력: data/raw/ftc_brand_stats_{2018~2025}.csv (+ startup, brands, area, hq: brand_features.load_stats가 같이 읽는다)
출력: data/service/brand_compare.json
  {업종: {"brands": [{brand, corp, years: {연도: 지표}, latest: {...}, rank: {...}}], "industry_avg": {연도: {...}}, "notes": [...]}}
지표(연도별): 가맹점수, 폐점률 ((계약종료+해지)/(가맹점+종료·해지)), 신규개점률, 명의변경률, 평균매출(원본 단위), 면적당매출, 창업비용(천원), 직영비율, 본사업력
순위: 같은 업종 안에서 가맹점 20곳 이상 브랜드만 (폐점률 낮은 순). 미만이면 sample_small=true.
한계: 공정위 정보공개서 기준이고 통계 연도는 신고 다음 해에 공개된다. 폐점률은 가맹점이 적으면 불안정하다. 인과나 성공 보장이 아니다.
"""
import json
import math
from pathlib import Path

import brand_features as bf
from build_labels import normalize_name

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "service" / "brand_compare.json"
YEARS = range(2018, 2026)
MIN_FRANCHISE = 20
MIN_YEARS = 3  # 순위는 통계가 3개 연도 이상 있는 브랜드만 (막 생긴 브랜드는 폐점이 아직 없어 0%로 나온다)


def clean(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    return round(float(v), 4)


def brand_key(name):
    vs = bf.variants(name)
    return max(vs, key=len) if vs else normalize_name(name or "")


def metrics(r):
    s = bf.stat_values(r)
    return {"가맹점수": clean(s["브랜드_가맹점수"]), "폐점률": clean(s["브랜드_폐점률"]), "신규개점률": clean(s["브랜드_신규개점률"]),
            "명의변경률": clean(s["브랜드_명의변경률"]), "평균매출": clean(s["브랜드_평균매출"]), "면적당매출": clean(s["브랜드_면적당매출"]),
            "창업비용_천원": clean(s["브랜드_창업비용"]), "직영비율": clean(s["브랜드_직영비율"]), "본사업력": clean(s["본사_업력"])}


def main():
    result = {}
    per = {ind: {} for ind in bf.INDUSTRY_MAP}
    for y in YEARS:
        index = bf.load_stats(y)
        for ind, (table, _, short) in index.items():
            seen = set()
            for row in list(table.values()) + list(short.values()):
                if (row.brandNm, row.corpNm) in seen:
                    continue
                seen.add((row.brandNm, row.corpNm))
                key = brand_key(row.brandNm)  # 연도마다 이름·법인이 바뀌는 브랜드(BBQ / 비비큐(BBQ), BHC 법인 변경)를 한 브랜드로 합친다
                slot = per[ind].setdefault(key, {})
                if y not in slot or (row.frcsCnt or 0) > slot[y]["_n"]:
                    slot[y] = {**metrics(row), "_n": row.frcsCnt or 0, "_name": row.brandNm, "_corp": row.corpNm}
    for ind, brands in per.items():
        items = []
        for key, years in brands.items():
            latest_y = max(years)
            name, corp = years[latest_y]["_name"], years[latest_y]["_corp"]
            years = {y: {k: v for k, v in d.items() if not k.startswith("_")} for y, d in years.items()}
            latest = years[latest_y]
            last3 = [years[y] for y in sorted(years)[-3:] if years[y]["폐점률"] is not None and years[y]["가맹점수"]]
            w = sum(r["가맹점수"] for r in last3)
            avg3 = round(sum(r["폐점률"] * r["가맹점수"] for r in last3) / w, 4) if w else None
            items.append({"brand": name, "corp": corp, "latest_year": latest_y, "years": {str(y): v for y, v in sorted(years.items())}, "latest": latest,
                          "stat_years": len(years), "폐점률_최근3년가중": avg3, "sample_small": (latest["가맹점수"] or 0) < MIN_FRANCHISE})
        ranked = sorted([b for b in items if b["latest_year"] >= 2024 and not b["sample_small"] and b["stat_years"] >= MIN_YEARS and b["폐점률_최근3년가중"] is not None],
                        key=lambda b: b["폐점률_최근3년가중"])
        for i, b in enumerate(ranked, 1):
            b["rank"] = {"폐점률_순위": i, "비교_브랜드수": len(ranked), "기준": "최근 3개 통계연도 폐점률(가맹점수 가중)"}
        for b in items:
            b.setdefault("rank", None)
        avg = {}
        for y in YEARS:
            rows = [b["years"][str(y)] for b in items if str(y) in b["years"] and (b["years"][str(y)]["가맹점수"] or 0) >= MIN_FRANCHISE]
            tot = sum(r["가맹점수"] for r in rows)
            if tot:
                pm = [r for r in rows if r["폐점률"] is not None]
                w = sum(r["가맹점수"] for r in pm)
                avg[str(y)] = {"브랜드수": len(rows), "가맹점수합": round(tot), "폐점률_가맹점수가중": round(sum(r["폐점률"] * r["가맹점수"] for r in pm) / w, 4) if w else None}
        result[ind] = {"brands": sorted(items, key=lambda b: -(b["latest"]["가맹점수"] or 0)), "industry_avg": avg,
                       "notes": ["공정위 정보공개서 기준 통계이며 통계 연도는 신고 다음 해에 공개된다.",
                                 f"가맹점 {MIN_FRANCHISE}곳 미만이거나 통계가 {MIN_YEARS}개 연도 미만인 브랜드는 순위에서 뺐다 (폐점률이 불안정하거나 아직 폐점이 없는 신생 브랜드).",
                                 "폐점률 = (계약종료+계약해지)/(가맹점수+종료·해지). 인과나 성공 보장이 아니다."]}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"저장: {OUT} ({OUT.stat().st_size / 1e6:.1f}MB)")
    for ind, v in result.items():
        n = len(v["brands"])
        ranked = [b for b in v["brands"] if b["rank"]]
        print(f"{ind}: 브랜드 {n}개, 순위 대상 {len(ranked)}개, 가맹점 20 미만 {sum(b['sample_small'] for b in v['brands'])}개, "
              f"2024 업종 평균 폐점률 {v['industry_avg'].get('2024', {}).get('폐점률_가맹점수가중')}")
        for b in sorted(ranked, key=lambda b: b["rank"]["폐점률_순위"])[:3]:
            print(f"   낮은 폐점률: {b['brand']} ({b['latest_year']}) 3년폐점률 {b['폐점률_최근3년가중']} 통계 {b['stat_years']}개년 가맹점 {b['latest']['가맹점수']:.0f} 창업비용 {b['latest']['창업비용_천원']}")
        for b in sorted(ranked, key=lambda b: -b["rank"]["폐점률_순위"])[:3]:
            print(f"   높은 폐점률: {b['brand']} ({b['latest_year']}) 3년폐점률 {b['폐점률_최근3년가중']} 통계 {b['stat_years']}개년 가맹점 {b['latest']['가맹점수']:.0f}")


if __name__ == "__main__":
    main()
