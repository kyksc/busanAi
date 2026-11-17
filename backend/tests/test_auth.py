import httpx
import pytest

import auth
from llm import AnalyzedInput

VALID_TOKEN = "valid-token"


@pytest.fixture
def supabase(monkeypatch):
    """로그인 검증을 켜고, Supabase /auth/v1/user 호출을 가짜 응답으로 바꾼다."""
    calls = []

    def fake_get(url, headers, timeout):
        calls.append({"url": url, "headers": headers})
        request = httpx.Request("GET", url)
        if headers["Authorization"] == f"Bearer {VALID_TOKEN}":
            return httpx.Response(200, json={"id": "user-1", "email": "a@b.c"}, request=request)
        return httpx.Response(401, json={"msg": "invalid JWT"}, request=request)

    monkeypatch.setattr(auth, "SUPABASE_URL", "https://test.supabase.co")
    monkeypatch.setattr(auth, "SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setattr(auth.httpx, "get", fake_get)
    return calls


def test_no_token_is_401(api, supabase):
    res = api.post("/chat", json={"message": "안녕"})
    assert res.status_code == 401
    assert res.headers["www-authenticate"] == "Bearer"
    assert supabase == []  # 토큰이 없으면 Supabase 에 묻지도 않는다


def test_wrong_scheme_is_401(api, supabase):
    assert api.post("/chat", json={"message": "안녕"}, headers={"Authorization": f"Token {VALID_TOKEN}"}).status_code == 401


def test_invalid_token_is_401(api, supabase):
    res = api.post("/predict", json={"dong": "전포1동", "category": "카페"}, headers={"Authorization": "Bearer expired"})
    assert res.status_code == 401
    assert "다시 로그인" in res.json()["detail"]


def test_explain_needs_login(api, supabase):
    assert api.post("/explain", json={"dong": "전포1동", "category": "카페"}).status_code == 401


def test_valid_token_passes(api, supabase, gemini):
    gemini.responses = [AnalyzedInput(intent="chitchat")]
    res = api.post("/chat", json={"message": "안녕"}, headers={"Authorization": f"Bearer {VALID_TOKEN}"})
    assert res.status_code == 200
    assert supabase[0]["url"] == "https://test.supabase.co/auth/v1/user"
    assert supabase[0]["headers"]["apikey"] == "anon-key"


def test_supabase_down_is_503(api, supabase, monkeypatch):
    def down(url, headers, timeout):
        raise httpx.ConnectError("unreachable")

    monkeypatch.setattr(auth.httpx, "get", down)
    res = api.post("/predict", json={"dong": "전포1동", "category": "카페"}, headers={"Authorization": f"Bearer {VALID_TOKEN}"})
    assert res.status_code == 503  # 로그인이 틀린 게 아니라 확인을 못 한 것 → 401 이 아님


def test_health_is_public_and_reports_auth(api, supabase):
    res = api.get("/health")
    assert res.status_code == 200
    assert res.json()["auth"] is True


def test_cors_preflight_allows_authorization_header(api, supabase):
    res = api.options("/chat", headers={
        "Origin": "http://localhost:5173",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,content-type",
    })
    assert res.status_code == 200
    assert "authorization" in res.headers["access-control-allow-headers"].lower()
    assert res.headers["access-control-allow-origin"] == "http://localhost:5173"
