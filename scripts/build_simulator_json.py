"""
조건 분석 페이지(frontend /simulator)가 읽는 정적 JSON을 도시별로 만든다.

입력: model/t_bc3h_all/{busan,seoul}/area_scores.json  (구, 행정동, 업종, 프랜차이즈) → 폐업위험·배수·등급 + SHAP 요인 상위 3개씩
        새 점수 공식 표 (11/26 develop, 상철 제안). 백엔드는 아직 예전 model/area_scores.json 을 읽는다
      model/t_bc3h_seoul/{busan,seoul}/dongs.json  (구 → 동 목록. 점수가 없는 동도 들어 있다. 새 폴더에는 없고 동 목록은 같다)
출력: frontend/public/data/simulator_{busan,seoul}.json  (페이지에서 그 도시를 고를 때 fetch로 받는다. 첫 화면 번들에 넣지 않는다)

화면은 배수(동 폐업위험 ÷ 같은 도시·업종·설정 평균)와 5단계 등급을 보여 준다. 폐업위험은 자리가 적을수록 업종 평균 쪽으로 당긴 값이다.
score(0~100 호환용 순위)는 안 쓰지만 배열 자리를 지키려고 남겨 둔다.

같은 동 이름이 여러 구에 있으므로(서울 신사동 등) 동은 (구, 동) 짝으로 구분하고 dongs 배열 번호로 가리킨다.
크기를 줄이려고 업종·동·피처를 번호로 바꾼 배열 형식으로 저장한다:
  rows[i] = [업종번호, 동번호, 프랜차이즈(0/1), 점수(호환용), 자리수, 생존쪽 요인들, 폐업쪽 요인들,
             배수, 폐업위험, 등급번호, 생활인구_일평균(없으면 null), 생활인구_수준번호(없으면 null)]
  업종평균은 행마다 같아서 avgRisk["업종번호|프랜차이즈"] 로 따로 둔다
  요인     = [피처번호, SHAP, 문장]   (동 중앙값은 문장 안에 들어 있고 화면에서 따로 쓰지 않아 뺐다)
pandas 없이 표준 라이브러리만 쓴다.

실행: python scripts/build_simulator_json.py          (두 도시 모두)
      python scripts/build_simulator_json.py seoul    (한 도시만)
"""
import json
import sys
from pathlib import Path

from dong_names import CITIES, NOTES, dong_list

ROOT = Path(__file__).resolve().parent.parent

# 학습 대상이던 원래 4업종을 목록 앞에 둔다. 나머지는 가나다순
MAIN_CATEGORIES = ["카페", "치킨", "편의점", "미용실"]
GRADES = ["매우 낮음", "낮음", "보통", "높음", "매우 높음"]  # 폐업 위험 등급 (make_score_tables.py 와 같은 이름)
POP_LEVELS = ["적음", "보통", "많음"]


def build(city):
    city_name = CITIES[city][0]
    src = ROOT / "model" / "t_bc3h_all" / city / "area_scores.json"
    out = ROOT / "frontend" / "public" / "data" / f"simulator_{city}.json"
    scores = json.loads(src.read_text(encoding="utf-8"))
    rows = scores["rows"]
    if scores.get("city") != city_name:
        raise SystemExit(f"{src.relative_to(ROOT)} 의 city 가 {scores.get('city')} 입니다 ({city_name} 이어야 함)")

    others = sorted({r["업종"] for r in rows} - set(MAIN_CATEGORIES), key=str)
    categories = [c for c in MAIN_CATEGORIES if any(r["업종"] == c for r in rows)] + others
    cat_index = {c: i for i, c in enumerate(categories)}

    by_gu = dong_list(ROOT, city)
    pairs = sorted((gu, d) for gu, ds in by_gu.items() for d in ds)
    dong_index = {p: i for i, p in enumerate(pairs)}
    dongs = []
    for gu, name in pairs:
        entry = {"name": name, "gu": gu}
        note = NOTES.get((city, gu, name))
        if note:
            entry["note"] = note
        dongs.append(entry)

    features = sorted({f["feature"] for r in rows for f in r["positive"] + r["negative"]})
    feat_index = {f: i for i, f in enumerate(features)}

    def factors(items):
        return [[feat_index[f["feature"]], f["shap"], f["text"]] for f in items]

    out_rows = []
    avg_risk = {}
    for r in rows:
        key = (r["구"], r["행정동"])
        if key not in dong_index:
            raise SystemExit(f"동 목록에 없는 동: {key}")
        out_rows.append([
            cat_index[r["업종"]],
            dong_index[key],
            int(r["프랜차이즈"]),
            r["score"],
            r["sites"],
            factors(r["positive"]),
            factors(r["negative"]),
            r["배수"],
            r["폐업위험"],
            GRADES.index(r["등급"]),
            r["생활인구_일평균"],
            None if r["생활인구_수준"] is None else POP_LEVELS.index(r["생활인구_수준"]),
        ])
        g = f'{cat_index[r["업종"]]}|{int(r["프랜차이즈"])}'
        if avg_risk.setdefault(g, r["업종평균"]) != r["업종평균"]:
            raise SystemExit(f"업종평균이 행마다 다릅니다: {r['업종']} 프랜차이즈={r['프랜차이즈']}")

    payload = {
        "city": city_name,
        "modelVersion": scores.get("model_version"),
        "how": scores.get("how"),
        "categories": categories,
        "dongs": dongs,
        "features": features,
        "grades": GRADES,
        "popLevels": POP_LEVELS,
        "avgRisk": avg_risk,
        "rows": out_rows,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    scored = len({row[1] for row in out_rows})
    print(f"[{city_name}] {len(out_rows)}행, 업종 {len(categories)}개, 동 {len(dongs)}개(점수 있는 동 {scored}개) 저장: "
          f"{out.relative_to(ROOT)} ({out.stat().st_size / 1024:.0f}KB)")


def main():
    for city in sys.argv[1:] or list(CITIES):
        build(city)


if __name__ == "__main__":
    main()
