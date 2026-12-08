"""대화 평가: 의도·슬롯(동, 업종) 추출 정확도 (PRD 3장 목표: 평가 질의 50개 기준 90% 이상)

실제 Gemini(GEMINI_MODEL_LITE)를 호출하므로 .env 가 필요하고 API 사용량이 든다 (질의당 1회 + 실패 시 재시도).
무료 등급은 모델별 분당 15회 제한이라 질의 사이에 DELAY_SECONDS 만큼 쉰다 (50개 약 4분).

실행 (backend/ 에서):
    python eval/run_eval.py
"""
import json
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

import llm  # noqa: E402
from llm import ChatMessage  # noqa: E402
from normalize import SUPPORTED_CATEGORIES, normalize_category, resolve_dong  # noqa: E402

CASES_PATH = Path(__file__).resolve().parent / "chat_eval.jsonl"
SLOT_INTENTS = {"predict", "compare", "fact_query"}  # 동·업종 슬롯을 채점하는 의도
DELAY_SECONDS = 4.5  # 60초 / 15회 = 4초 + 여유


def same_category(got: str | None, expected: str | None):
    got = normalize_category(got)
    if got == expected:
        return True
    # 지원하지 않는 업종끼리는 같은 답으로 본다 ('한식당' vs '한식' → 둘 다 "4개 업종만 가능" 안내)
    return got is not None and expected is not None and got not in SUPPORTED_CATEGORIES and expected not in SUPPORTED_CATEGORIES


def dong_key(text: str):
    # 표현이 달라도 같은 행정동(또는 같은 후보 묶음)으로 풀리면 같은 답으로 본다. 예: '서면' == '부전동'
    result = resolve_dong(text)
    if result.status == "ok":
        return result.dong
    if result.status == "district":
        return (result.city, result.gu)
    if result.status in ("ambiguous", "legal_group"):  # '전포' 와 '전포동' 은 같은 전포1·2동 묶음
        return tuple(sorted(result.candidates))
    return text.replace(" ", "")


def dong_keys(dongs: list[str]):
    return sorted(map(str, (dong_key(d) for d in dongs if d and d.strip())))


def main():
    if not llm.is_ready():
        sys.exit("GEMINI_API_KEY / GEMINI_MODEL_LITE 가 .env 에 없습니다.")

    cases = [json.loads(line) for line in CASES_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    intent_ok = slot_ok = slot_total = 0
    failures = []

    for i, case in enumerate(cases):
        if i:
            time.sleep(DELAY_SECONDS)
        history = [ChatMessage(**m) for m in case.get("history", [])]
        got = llm.analyze_user_input(case["message"], history)
        if got is None:
            failures.append((case, "Gemini 호출 실패"))
            if case["intent"] in SLOT_INTENTS:
                slot_total += 1
            continue

        problems = []
        if got.intent == case["intent"]:
            intent_ok += 1
        else:
            problems.append(f"intent {got.intent} ≠ {case['intent']}")

        if case["intent"] in SLOT_INTENTS:
            slot_total += 1
            if dong_keys(got.dongs) != dong_keys(case.get("dongs", [])):
                problems.append(f"dongs {got.dongs} ≠ {case.get('dongs')}")
            if not same_category(got.category, case.get("category")):
                problems.append(f"category {got.category} ≠ {case.get('category')}")
            if not any(p.startswith(("dongs", "category")) for p in problems):
                slot_ok += 1

        for flag in ("mentions_brand", "franchise"):
            if flag in case and getattr(got, flag) != case[flag]:
                problems.append(f"{flag} {getattr(got, flag)} ≠ {case[flag]}")

        if problems:
            failures.append((case, "; ".join(problems)))

    for case, reason in failures:
        print(f"❌ #{case['id']} \"{case['message']}\" → {reason}")

    print(f"\n의도 정확도: {intent_ok}/{len(cases)} = {intent_ok / len(cases):.1%}")
    print(f"슬롯 정확도: {slot_ok}/{slot_total} = {slot_ok / slot_total:.1%}  (대상 의도: {', '.join(sorted(SLOT_INTENTS))})")
    print(f"모델: {llm.lite_model_name}")


if __name__ == "__main__":
    main()
