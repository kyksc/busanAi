"""창업하기 미션 1 '사장님 프로필'용 데이터: 질문·유형·추천 규칙과 38업종 수치를 한 JSON으로 만든다 (화면 기획: docs/startup_mission_spec.md).

업종 수치 (부산·서울 38업종 학습셋, C:/busanAi-ext/data/processed{,_seoul})
  점포수              관측 2024-12 점포 수 (도시별)
  폐업률_1년           관측 2022~2024 세 해의 1년 안 폐업 비율 (도시별, 점포 수 가중). 인허가 미매칭 포함 전체 점포
  프랜차이즈비중        프랜차이즈여부 평균 (관측 2024-12, 두 도시 합)
  창업비용_중앙값_만원   브랜드와 연결된 점포의 브랜드 창업비용 중앙값 (공정위 가맹금+교육비+보증금+기타. 점포 임대 보증금·권리금 제외)
  평균매출_중앙값_만원   같은 점포들의 브랜드 가맹점 평균 연매출 중앙값 (공정위, 0은 결측)
  브랜드연결_점포수      위 두 값의 근거가 된 점포 수. 50 미만이면 값을 비운다 (약국·치과처럼 프랜차이즈가 거의 없는 업종, 소수 브랜드에 치우친 값)
업종 속성 (판단값, 데이터 아님. 아래 ATTR에 근거를 적었다)
  직접운영  1 시설 관리 중심 / 2 응대·판매 중심 / 3 조리·시술을 직접
  자격     창업에 면허·국가자격이 필요한 업종
  야간     영업이 주로 밤에 이뤄지는 업종

추천 규칙 (프론트에서 그대로 계산, 아래 recommend()와 같다)
  성향 점수 2개(0~1): 도전(안정 0 ↔ 도전 1), 직접(관리 0 ↔ 직접 1). 질문마다 A/B 답이 한쪽 축에 0 또는 1을 준다 -> 축별 평균
  업종 위치: 도전 = 폐업률_1년(선택 도시) 38업종 안 백분위, 직접 = (직접운영 - 1) / 2
  사용자 도전 목표 = 0.2 + 0.6 x 도전 점수 (도전형도 폐업률이 가장 높은 업종을 겨누지 않게 0.2~0.8로 좁힌다)
  적합도 = 1 - (|도전 목표 - 업종 도전| + |사용자 직접 - 업종 직접|) / 2
  제외: 추천제외 업종(업종 이름으로 안내가 안 되는 '그 외 기타 간이 음식점', 영업허가가 따로 필요한 '일반 유흥 주점'),
        자격이 필요한데 그 자격이 없음, 야간 업종인데 밤 영업 불가.
  부업(가게에 오래 못 있음)이면 직접운영 3 업종 적합도 -0.15, 가진 자격으로 하는 업종은 +0.1 (자격을 따 둔 이유가 있으니)
  상위 5개를 추천 업종으로 보여 준다
실행: .venv/Scripts/python.exe scripts/build_startup_profile.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
EXT = ROOT.parent / "busanAi-ext" / "data"
OUT = ROOT / "data" / "service" / "startup_profile.json"
CITIES = {"부산": EXT / "processed", "서울": EXT / "processed_seoul"}
RATE_SPLITS = ["train", "val", "test"]  # 관측 2022·2023·2024
MIN_BRAND_STORES = 50
NO_RECOMMEND = {"그 외 기타 간이 음식점", "일반 유흥 주점"}

# 직접운영 1~3, 자격, 야간. 업종 이름은 38업종(상권업종소분류명)과 같다
ATTR = {
    "백반/한정식": (3, None, False), "돼지고기 구이/찜": (3, None, False), "국/탕/찌개류": (3, None, False),
    "국수/칼국수": (3, None, False), "해산물 구이/찜": (3, None, False), "족발/보쌈": (3, None, False),
    "곱창 전골/구이": (3, None, False), "닭/오리고기 구이/찜": (3, None, False), "냉면/밀면": (3, None, False),
    "김밥/만두/분식": (3, None, False), "중국집": (3, None, False), "경양식": (3, None, False),
    "일식 회/초밥": (3, None, False), "횟집": (3, None, False), "그 외 기타 간이 음식점": (3, None, False),
    "치킨": (3, None, False), "피자": (3, None, False), "버거": (3, None, False),
    "요리 주점": (3, None, True), "일반 유흥 주점": (2, None, True), "생맥주 전문": (2, None, True),
    "카페": (2, None, False), "빵/도넛": (3, None, False),
    "편의점": (2, None, True), "담배/전자담배 소매업": (2, None, False), "의료기기 소매업": (2, None, False),
    "안경렌즈 소매업": (3, "안경사", False), "약국": (3, "약사", False), "치과의원": (3, "치과의사", False),
    "미용실": (3, "미용사(일반)", False), "피부 관리실": (3, "미용사(피부)", False), "네일숍": (3, "미용사(네일)", False),
    "PC방": (1, None, True), "노래방": (1, None, True), "당구장": (1, None, True),
    "헬스장": (2, None, False), "목욕탕/사우나": (1, None, False), "여관/모텔": (1, None, True),
}

AXES = {"도전": "안정 0 ↔ 도전 1", "직접": "관리 0 ↔ 직접 1"}
# 성향 질문: A를 고르면 axis에 a, B를 고르면 b (0 또는 1)
QUESTIONS = [
    {"id": "q1", "axis": "도전", "text": "가게 매출, 어느 쪽이 더 끌리세요?",
     "A": ("들쭉날쭉해도 크게 벌 기회가 있는 쪽", 1), "B": ("많이 못 벌어도 매달 꾸준한 쪽", 0)},
    {"id": "q2", "axis": "도전", "text": "처음 1년 동안 적자가 나면?",
     "A": ("버틸 여유가 있어요", 1), "B": ("몇 달 안에 자리 잡아야 해요", 0)},
    {"id": "q3", "axis": "도전", "text": "어떤 아이템을 고르시겠어요?",
     "A": ("요즘 뜨는 새로운 아이템", 1), "B": ("오래 검증된 익숙한 아이템", 0)},
    {"id": "q4", "axis": "도전", "text": "가게 자리는요?",
     "A": ("경쟁이 많아도 사람이 몰리는 번화가", 1), "B": ("경쟁이 적은 조용한 동네", 0)},
    {"id": "q5", "axis": "직접", "text": "가게에서 더 즐거운 일은?",
     "A": ("직접 만들고 손님을 응대하는 일", 1), "B": ("사람과 매장을 관리하는 일", 0)},
    {"id": "q6", "axis": "직접", "text": "기술이 필요한 업종이라면?",
     "A": ("배워서 내가 직접 하고 싶어요", 1), "B": ("기술보다 운영이 단순한 게 좋아요", 0)},
    {"id": "q7", "axis": "직접", "text": "일하는 방식은요?",
     "A": ("혼자 또는 가족과 꾸려 가고 싶어요", 1), "B": ("직원을 두고 관리하고 싶어요", 0)},
    {"id": "q8", "axis": "직접", "text": "하루에 가게에 있을 수 있는 시간은?", "parttime_if": "B",
     "A": ("거의 하루 종일 있을 수 있어요", 1), "B": ("다른 일과 같이 해야 해요", 0)},
]
# 유형 이름·문구는 우리가 새로 쓴 것 (다른 서비스의 유형 이름·문구를 가져오지 않는다)
TYPES = [
    {"id": "field_challenger", "name": "현장 승부형", "도전": "high", "직접": "high",
     "summary": "직접 뛰면서 매출을 키우는 사장님",
     "strengths": ["손님 반응을 보고 바로 바꾸는 실행력이 있어요", "바쁜 날을 기회로 여겨요", "메뉴와 서비스로 승부를 걸 줄 알아요"],
     "cautions": ["매출이 큰 업종일수록 폐업도 많아요. 첫해 운영비를 넉넉히 잡으세요", "혼자 다 하려다 지치기 쉬워요", "유행 아이템은 수명이 짧을 수 있어요"]},
    {"id": "field_steady", "name": "꾸준 현장형", "도전": "low", "직접": "high",
     "summary": "손에 익은 일로 오래 가는 가게를 만드는 사장님",
     "strengths": ["단골을 만드는 꾸준함이 있어요", "기술과 품질을 중요하게 여겨요", "무리한 확장보다 안정을 택해요"],
     "cautions": ["매출이 크게 늘기는 어려워요. 고정비를 낮게 잡으세요", "몸이 재산이라 쉬는 날을 정해 두세요", "자격이 필요한 업종은 준비 기간을 계산하세요"]},
    {"id": "system_builder", "name": "운영 설계형", "도전": "high", "직접": "low",
     "summary": "사람과 시스템을 짜서 매장을 키우는 사장님",
     "strengths": ["숫자와 운영 구조를 먼저 봐요", "직원에게 맡기고 관리하는 데 익숙해요", "여러 매장으로 넓힐 그림을 그려요"],
     "cautions": ["인건비가 수익을 갉아먹지 않는지 먼저 계산하세요", "현장을 너무 비우면 품질이 흔들려요", "야간 업종은 관리 인력이 더 필요해요"]},
    {"id": "safe_manager", "name": "안정 관리형", "도전": "low", "직접": "low",
     "summary": "위험을 줄이고 관리로 꾸려 가는 사장님",
     "strengths": ["손실을 줄이는 판단이 빨라요", "운영이 단순한 업종을 고를 줄 알아요", "다른 일과 병행할 수 있게 설계해요"],
     "cautions": ["시설 업종은 초기 설비비가 커요", "운영이 쉬운 업종일수록 주변 경쟁을 꼭 확인하세요", "무인·관리형도 민원·보안 관리는 필요해요"]},
]
PROFILE_FIELDS = [
    {"id": "city", "label": "어디서 창업하실 건가요?", "type": "single", "options": ["부산", "서울"], "required": True, "use": "업종 수치·폐업률 도시 선택"},
    {"id": "age", "label": "나이대", "type": "single", "options": ["20대", "30대", "40대", "50대", "60대 이상"], "required": True,
     "use": "추천에는 쓰지 않음. 자금 미션에서 청년(만 39세 이하)·중장년 지원 사업 안내"},
    {"id": "job", "label": "지금 하고 계신 일", "type": "single",
     "options": ["직장인", "주부", "학생", "구직 중", "자영업자", "프랜차이즈 본사 근무", "부동산 근무", "기타(직접 입력)"], "required": True,
     "use": "추천에는 쓰지 않음. 자영업자는 결과 화면에 업종 전환 안내 문구"},
    {"id": "has_store", "label": "상가를 갖고 계신가요?", "type": "toggle", "required": False, "use": "예산 미션에서 보증금·권리금 0으로 시작"},
    {"id": "licenses", "label": "갖고 계신 자격증", "type": "multi",
     "options": ["없음", "미용사(일반)", "미용사(피부)", "미용사(네일)", "안경사", "약사", "치과의사"], "required": True, "use": "자격 업종 제외 규칙"},
    {"id": "night_ok", "label": "밤 늦게 여는 가게도 괜찮으세요?", "type": "yesno", "required": True, "use": "야간 업종 제외 규칙"},
]


def industry_table():
    rows = {}
    for city, path in CITIES.items():
        rate = pd.concat([pd.read_parquet(path / f"{s}.parquet", columns=["업종", "survived"]) for s in RATE_SPLITS])
        rate["업종"] = rate["업종"].astype(str)
        g = rate.groupby("업종").survived.agg(["size", "mean"])
        last = pd.read_parquet(path / "test.parquet", columns=["업종"])
        cnt = last["업종"].astype(str).value_counts()
        for ind in ATTR:
            r = rows.setdefault(ind, {"업종": ind})
            r[f"점포수_{city}"] = int(cnt.get(ind, 0))
            r[f"폐업률_1년_{city}"] = round(1 - float(g.loc[ind, "mean"]), 4)
    both = pd.concat([pd.read_parquet(p / "test.parquet", columns=["업종", "프랜차이즈여부", "브랜드_매칭", "브랜드_창업비용", "브랜드_평균매출"])
                      for p in CITIES.values()])
    both["업종"] = both["업종"].astype(str)
    for ind, d in both.groupby("업종"):
        r = rows[ind]
        r["프랜차이즈비중"] = round(float(d["프랜차이즈여부"].mean()), 4)
        b = d[d["브랜드_매칭"] == 1]
        cost, sales = b["브랜드_창업비용"].replace(0, np.nan).dropna(), b["브랜드_평균매출"].replace(0, np.nan).dropna()
        r["브랜드연결_점포수"] = int(len(b))
        r["창업비용_중앙값_만원"] = round(float(cost.median()) / 10) if len(cost) >= MIN_BRAND_STORES else None
        r["평균매출_중앙값_만원"] = round(float(sales.median()) / 10) if len(sales) >= MIN_BRAND_STORES else None
    for ind, (hands, lic, night) in ATTR.items():
        rows[ind].update({"직접운영": hands, "자격": lic, "야간": night, "추천제외": ind in NO_RECOMMEND})
    return [rows[i] for i in ATTR]


def recommend(industries, city, answers, licenses=(), night_ok=True, top=5):
    """answers: {질문 id: 'A' | 'B'}. 프론트 계산과 같은 규칙 (모듈 설명 참고)."""
    score = {a: [] for a in AXES}
    parttime = False
    for q in QUESTIONS:
        pick = answers[q["id"]]
        score[q["axis"]].append(q[pick][1])
        parttime |= q.get("parttime_if") == pick
    user = {a: float(np.mean(v)) for a, v in score.items()}
    rates = np.array([r[f"폐업률_1년_{city}"] for r in industries])
    out = []
    for r, rate in zip(industries, rates):
        if r["추천제외"] or (r["자격"] and r["자격"] not in licenses) or (r["야간"] and not night_ok):
            continue
        pos = {"도전": float((rates < rate).mean()), "직접": (r["직접운영"] - 1) / 2}
        fit = 1 - (abs(0.2 + 0.6 * user["도전"] - pos["도전"]) + abs(user["직접"] - pos["직접"])) / 2
        if parttime and r["직접운영"] == 3:
            fit -= 0.15
        if r["자격"] and r["자격"] in licenses:
            fit += 0.1
        out.append((round(fit, 3), r["업종"]))
    t = ("field" if user["직접"] >= 0.5 else "system" if user["도전"] >= 0.5 else "safe")
    t = {"field": "field_challenger" if user["도전"] >= 0.5 else "field_steady", "system": "system_builder", "safe": "safe_manager"}[t]
    return t, user, sorted(out, reverse=True)[:top]


def main():
    industries = industry_table()
    spec = {
        "version": "2026-11-15", "source": "scripts/build_startup_profile.py",
        "axes": AXES, "profile_fields": PROFILE_FIELDS,
        "questions": [{"id": q["id"], "axis": q["axis"], "text": q["text"], **({"parttime_if": q["parttime_if"]} if "parttime_if" in q else {}),
                       "A": {"label": q["A"][0], "value": q["A"][1]}, "B": {"label": q["B"][0], "value": q["B"][1]}} for q in QUESTIONS],
        "types": TYPES,
        "type_rule": "직접 >= 0.5 이면 현장(도전 >= 0.5 승부형, 아니면 꾸준형), 직접 < 0.5 이면 도전 >= 0.5 운영 설계형, 아니면 안정 관리형",
        "recommend_rule": {"industry_도전": "선택 도시 폐업률_1년의 38업종 안 백분위 (자기보다 낮은 업종 비율)",
                           "industry_직접": "(직접운영 - 1) / 2", "user_도전_target": "0.2 + 0.6 x 도전 점수",
                           "fit": "1 - (|도전 목표 - 업종 도전| + |직접 차이|) / 2",
                           "exclude": ["추천제외 = true", "자격 필요 업종인데 자격 없음", "야간 업종인데 night_ok = false"],
                           "parttime_penalty": {"when": "q8 = B", "직접운영": 3, "fit": -0.15},
                           "license_bonus": {"when": "업종 자격을 가짐", "fit": 0.1}, "top": 5},
        "industries": industries,
        "notes": ["폐업률은 상가정보에서 1년 뒤 사라진 비율 (관측 2022~2024 평균). 공정위 폐점률과 다르다",
                  "창업비용·평균매출은 실제 부산·서울 점포와 연결된 브랜드의 중앙값. 개인 점포는 포함되지 않는다",
                  "직접운영·자격·야간은 판단값이다. 성별은 묻지 않거나 선택 항목으로 두고, 추천에는 쓰지 않는다"],
    }
    OUT.write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"저장: {OUT} ({OUT.stat().st_size / 1e3:.0f}KB), 업종 {len(industries)}개")
    df = pd.DataFrame(industries).set_index("업종")
    print(df[["점포수_부산", "점포수_서울", "폐업률_1년_부산", "폐업률_1년_서울", "프랜차이즈비중", "브랜드연결_점포수",
              "창업비용_중앙값_만원", "평균매출_중앙값_만원", "직접운영"]].to_string())
    print("\n유형별 추천 예시 (부산, 자격 없음, 밤 영업 가능)")
    for name, pick in [("모두 A", "A"), ("모두 B", "B")]:
        print(name, recommend(industries, "부산", {q["id"]: pick for q in QUESTIONS}))
    mixed = {"q1": "A", "q2": "A", "q3": "A", "q4": "A", "q5": "B", "q6": "B", "q7": "B", "q8": "B"}
    print("도전 + 관리", recommend(industries, "부산", mixed))
    mixed = {"q1": "B", "q2": "B", "q3": "B", "q4": "B", "q5": "A", "q6": "A", "q7": "A", "q8": "A"}
    print("안정 + 직접", recommend(industries, "부산", mixed))


if __name__ == "__main__":
    main()
