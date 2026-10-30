import os

import httpx
from dotenv import load_dotenv
from fastapi import Header, HTTPException

# ==========================================
# Supabase 로그인 토큰 검증
# ==========================================
# 프론트가 보내는 Authorization: Bearer <access_token> 을 Supabase Auth(/auth/v1/user)에 물어 확인한다.
# 서명 키 종류(HS256 / 비대칭 키)와 상관없이 동작하고, 새 라이브러리가 필요 없다 (httpx 는 google-genai 의존성).
# 호출당 약 0.1~0.3초 추가 → Gemini 호출(수 초)에 비하면 작다.
# anon 키는 공개 키라 백엔드에도 그대로 쓴다. service_role 키는 필요 없으므로 두지 않는다.
load_dotenv(override=True)

SUPABASE_URL = (os.getenv("SUPABASE_URL") or "").rstrip("/") or None
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY")
TIMEOUT_SECONDS = 5

if SUPABASE_URL and SUPABASE_ANON_KEY:
    print("✅ Supabase 로그인 검증 사용")
else:
    # 로컬 개발용. 배포 환경에서는 반드시 두 값을 넣어야 API 가 로그인 사용자만 받는다
    print("⚠️ 경고: SUPABASE_URL / SUPABASE_ANON_KEY 가 없어 로그인 검증을 끕니다. (누구나 API 호출 가능)")

def is_enabled():
    return bool(SUPABASE_URL and SUPABASE_ANON_KEY)

def verify_token(token: str):
    """유효하면 Supabase 사용자 dict, 토큰이 틀리거나 만료됐으면 None. Supabase 에 닿지 못하면 예외."""
    res = httpx.get(
        f"{SUPABASE_URL}/auth/v1/user",
        headers={"apikey": SUPABASE_ANON_KEY, "Authorization": f"Bearer {token}"},
        timeout=TIMEOUT_SECONDS,
    )
    if res.status_code == 200:
        return res.json()
    if res.status_code in (401, 403):
        return None
    res.raise_for_status()  # 5xx 등 → 호출부에서 503
    return None

def unauthorized(detail: str):
    return HTTPException(status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"})

def require_user(authorization: str | None = Header(default=None)):
    """FastAPI 의존성. 로그인 검증이 꺼져 있으면 None, 켜져 있으면 검증된 사용자 dict."""
    if not is_enabled():
        return None
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise unauthorized("로그인이 필요합니다.")
    try:
        user = verify_token(token)
    except httpx.HTTPError as e:
        print("Supabase 로그인 검증 에러:", e)
        raise HTTPException(status_code=503, detail="로그인 확인 서버에 연결하지 못했습니다. 잠시 후 다시 시도해주세요.")
    if user is None:
        raise unauthorized("로그인이 만료되었거나 올바르지 않습니다. 다시 로그인해주세요.")
    return user
