"""Gemini 가 느릴 때도 /chat 이 프론트 30초 제한 안에 끝나는지 (시간 예산). 기한은 테스트용으로 짧게 줄인다."""
import time

import pytest

import llm
from conftest import Slow
from llm import AnalyzedInput

ANALYZED = AnalyzedInput(intent="predict", dongs=["전포1동"], category="카페")


@pytest.fixture
def short_deadlines(monkeypatch):
    monkeypatch.setattr(llm, "ANALYZE_DEADLINE_S", 0.4)
    monkeypatch.setattr(llm, "ANSWER_DEADLINE_S", 0.8)
    monkeypatch.setattr(llm, "LITE_RESERVE_S", 0.4)
    monkeypatch.setattr(llm, "MIN_ATTEMPT_S", 0.05)


def timed_chat(api, message):
    started = time.monotonic()
    res = api.post("/chat", json={"message": message})
    return res, time.monotonic() - started


def test_slow_flash_and_lite_fall_back_to_template_within_deadline(api, gemini, short_deadlines):
    gemini.responses = [ANALYZED, Slow(3, "늦은 Flash 답변"), Slow(3, "늦은 Lite 답변")]
    res, elapsed = timed_chat(api, "전포1동 카페")
    assert res.status_code == 200
    assert res.json()["reply"].startswith("전포1동 카페의 점수는 8.7점")  # 템플릿 답변
    assert elapsed < 1.5  # 분석 + 답변 기한(0.8초) 안에 끝남 (늦은 호출을 기다리지 않음)


def test_slow_flash_falls_back_to_lite_answer(api, gemini, short_deadlines):
    gemini.responses = [ANALYZED, Slow(3, "늦은 Flash 답변"), "전포1동 카페는 8.7점이에요."]
    res, elapsed = timed_chat(api, "전포1동 카페")
    assert res.json()["reply"] == "전포1동 카페는 8.7점이에요."
    assert elapsed < 1.5
    assert [c["model"] for c in gemini.calls] == ["fake-lite", "fake-main", "fake-lite"]


def test_slow_analysis_returns_503_within_deadline(api, gemini, short_deadlines):
    gemini.responses = [Slow(3, ANALYZED)]
    res, elapsed = timed_chat(api, "전포1동 카페")
    assert res.status_code == 503
    assert elapsed < 1.0


def test_no_retry_started_after_deadline(gemini, monkeypatch):
    # 첫 시도가 기한 대부분을 쓰고 실패하면, 남은 시간이 MIN_ATTEMPT_S 보다 짧아 재시도하지 않는다
    monkeypatch.setattr(llm, "MIN_ATTEMPT_S", 0.3)
    gemini.responses = [Slow(0.3, RuntimeError("503 UNAVAILABLE")), "재시도 답변"]
    assert llm._generate("fake-main", "질문", deadline=time.monotonic() + 0.5, stage="테스트") is None
    assert len(gemini.calls) == 1


def test_every_call_gets_request_timeout(gemini):
    gemini.responses = ["답"]
    captured = {}
    original = gemini.generate_content

    def spy(model, contents, config):
        captured["timeout"] = config.http_options.timeout
        return original(model=model, contents=contents, config=config)

    gemini.generate_content = spy
    llm._generate("fake-main", "질문", deadline=time.monotonic() + 5)
    assert captured["timeout"] == 10_000  # 남은 5초보다 API 최소값(10초)이 커서 10초. 실제 기한은 결과 대기가 지킨다
    gemini.responses = ["답"]
    llm._generate("fake-main", "질문", deadline=time.monotonic() + 15)
    assert 14_000 <= captured["timeout"] <= 15_000
