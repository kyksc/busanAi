import sys
from pathlib import Path

import pytest

# backend/ 를 import 경로에 추가 (uvicorn 을 backend/ 에서 실행하는 것과 동일한 구조)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import llm  # noqa: E402

SAMPLE_SCORES = Path(__file__).resolve().parent / "fixtures" / "area_scores_sample.json"
SAMPLE_ALIAS_SCORES = Path(__file__).resolve().parent / "fixtures" / "alias_scores_sample.json"  # 해리단길 카페만
SAMPLE_SEOUL_SCORES = Path(__file__).resolve().parent / "fixtures" / "seoul_scores_sample.json"  # 신사동·역삼동·중앙동 카페


class Slow:
    """느린 Gemini 응답 흉내: delay 초 뒤에 value 를 돌려준다 (시간 예산 테스트용)."""

    def __init__(self, delay, value):
        self.delay, self.value = delay, value


class FakeResponse:
    def __init__(self, value):
        self.parsed = value if not isinstance(value, str) else None
        self.text = value if isinstance(value, str) else value.model_dump_json()


class FakeModels:
    """실제 Gemini 대신 미리 넣어 둔 응답을 순서대로 돌려준다. 예외를 넣으면 그 호출은 실패한다."""

    def __init__(self):
        self.responses = []
        self.calls = []

    def generate_content(self, model, contents, config):
        self.calls.append({"model": model, "contents": contents})
        value = self.responses.pop(0)
        if isinstance(value, Slow):
            import time
            time.sleep(value.delay)
            value = value.value
        if isinstance(value, Exception):
            raise value
        return FakeResponse(value)


class FakeClient:
    def __init__(self):
        self.models = FakeModels()


@pytest.fixture
def gemini(monkeypatch):
    fake = FakeClient()
    llm.clear_cache()  # 앞 테스트의 답변이 기억돼 가짜 응답을 건너뛰지 않게
    monkeypatch.setattr(llm, "client", fake)
    monkeypatch.setattr(llm, "lite_model_name", "fake-lite")
    monkeypatch.setattr(llm, "main_model_name", "fake-main")
    return fake.models


@pytest.fixture
def api(monkeypatch):
    """점수표는 tests/fixtures 의 작은 샘플을 쓴다 (실제 model/area_scores.json 과 같은 형식).
    로그인 검증은 끈 상태로 시작한다 (로컬 .env 에 Supabase 값이 있어도 테스트 결과가 같도록). 켜는 테스트는 test_auth.py"""
    from fastapi.testclient import TestClient
    import auth
    import main
    import predictor

    monkeypatch.setattr(main, "QUICK_PARSE", False)  # 가짜 Gemini 응답 순서(분석 → 답변)를 유지. 켜는 테스트는 test_quick_parse.py
    monkeypatch.setattr(predictor, "AREA_SCORES_PATH", SAMPLE_SCORES)
    monkeypatch.setattr(predictor, "SEOUL_SCORES_PATH", SAMPLE_SEOUL_SCORES)  # 동 조회표는 실제 data/seoul_dongs.json
    monkeypatch.setattr(predictor, "ALIAS_SCORES_PATH", SAMPLE_ALIAS_SCORES)  # 구역 모양·자리 수는 실제 alias_areas.geojson
    monkeypatch.setattr(auth, "SUPABASE_URL", None)
    with TestClient(main.app) as client:
        yield client
