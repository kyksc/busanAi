"""
조건 선택 페이지(frontend /simulator)가 읽는 정적 JSON을 만든다.

입력: model/area_scores.json  (구, 행정동, 업종, 프랜차이즈) → 점수 + SHAP 요인 상위 3개씩 (백엔드 /predict와 같은 표)
      backend/data/busan_dongs.json  (동 대표 좌표)
출력: frontend/public/data/simulator.json  (페이지에 들어갈 때 fetch로 받는다. 첫 화면 번들에 넣지 않는다)

점수(score)는 "같은 업종·같은 프랜차이즈 설정 안에서 동끼리 비교한 백분위"다. 업종끼리는 비교할 수 없다.
diffFromAvg는 백엔드 predictor.py와 같게 (업종, 프랜차이즈) 평균과의 차이로 프론트에서 계산한다.

크기를 줄이려고 업종·동·피처를 번호로 바꾼 배열 형식으로 저장한다:
  rows[i] = [업종번호, 동번호, 프랜차이즈(0/1), 점수, 자리수, 생존쪽 요인들, 폐업쪽 요인들]
  요인     = [피처번호, 값, SHAP, 문장]
pandas 없이 표준 라이브러리만 쓴다.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCORES = ROOT / "model" / "area_scores.json"
DONG_TABLE = ROOT / "backend" / "data" / "busan_dongs.json"
OUT = ROOT / "frontend" / "public" / "data" / "simulator.json"

# 학습 대상이던 원래 4업종을 목록 앞에 둔다. 나머지는 가나다순
MAIN_CATEGORIES = ["카페", "치킨", "편의점", "미용실"]


def main():
    scores = json.loads(SCORES.read_text(encoding="utf-8"))
    coords = json.loads(DONG_TABLE.read_text(encoding="utf-8"))["admin_dongs"]
    rows = scores["rows"]

    others = sorted({r["업종"] for r in rows} - set(MAIN_CATEGORIES), key=str)
    categories = [c for c in MAIN_CATEGORIES if any(r["업종"] == c for r in rows)] + others
    cat_index = {c: i for i, c in enumerate(categories)}

    dong_names = sorted({r["행정동"] for r in rows if r["행정동"] in coords})
    dong_index = {d: i for i, d in enumerate(dong_names)}
    dongs = [{"name": d, "gu": coords[d]["gu"], "lat": coords[d]["lat"], "lng": coords[d]["lng"]} for d in dong_names]

    features = sorted({f["feature"] for r in rows for f in r["positive"] + r["negative"]})
    feat_index = {f: i for i, f in enumerate(features)}

    def factors(items):
        return [[feat_index[f["feature"]], f["value"], f["shap"], f["text"]] for f in items]

    out_rows, skipped = [], set()
    for r in rows:
        if r["행정동"] not in dong_index:
            skipped.add(r["행정동"])
            continue
        if coords[r["행정동"]]["gu"] != r["구"]:
            raise SystemExit(f"구가 다릅니다: {r['행정동']} 점수표 {r['구']} / 좌표표 {coords[r['행정동']]['gu']}")
        out_rows.append([
            cat_index[r["업종"]],
            dong_index[r["행정동"]],
            int(r["프랜차이즈"]),
            r["score"],
            r["sites"],
            factors(r["positive"]),
            factors(r["negative"]),
        ])

    payload = {
        "modelVersion": scores.get("model_version"),
        "how": scores.get("how"),
        "categories": categories,
        "dongs": dongs,
        "features": features,
        "rows": out_rows,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(out_rows)}행, 업종 {len(categories)}개, 동 {len(dongs)}개 저장: {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1024:.0f}KB)")
    if skipped:
        print(f"좌표가 없어 제외한 동: {sorted(skipped)}")


if __name__ == "__main__":
    main()
