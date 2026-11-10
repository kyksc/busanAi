# 🚀 BusanAI 백엔드

**FastAPI** + **Gemini** (C. 백엔드·LLM). 사용자의 자연어 질문에서 동·업종을 뽑고(Flash-Lite),
슬롯을 검증해 모델 점수표 결과를 찾은 뒤, 그 결과 JSON만 근거로 답변을 만든다(Flash). **판단은 XGBoost, 말하기는 Gemini.**

## 🛠 기술 스택
- Python 3.11 (PRD 14장)
- FastAPI / Uvicorn
- Pydantic, python-dotenv
- google-genai (Gemini)
- XGBoost 3.2.0 (model/predict.py 실시간 예측을 붙일 때)

## 📁 구조
```
backend/
  main.py            FastAPI 앱, /chat · /predict · /explain · /health, 의도별 분기·슬롯 검증·되묻기
  auth.py            Supabase 로그인 토큰 검증 (/chat · /predict · /explain 에 적용)
  sql/               Supabase SQL Editor 에서 한 번 실행하는 표 정의 (analysis_history)
  llm.py             Gemini 호출(재시도 2회, 429 즉시 포기, 답변 모델 실패 시 Flash-Lite 로 답변), 의도·슬롯 추출, 답변 생성 + 숫자 환각 검사
  normalize.py       업종 동의어 → 4개 업종, 동 이름 → 행정동 확정
  predictor.py       model/area_scores.json(모델 담당 점수표, 지금은 T_bc3h) 로드 → PredictResponse 로 변환 (파일 없으면 더미)
  data/busan_dongs.json      부산 행정동 206개 조회표 (scripts/build_dong_table.py 로 생성)
  scripts/build_dong_table.py
  tests/             pytest (Gemini 는 가짜 클라이언트로 대체 → API 비용 없음)
  eval/              대화 평가 질의 50개 + 실행 스크립트 (실제 Gemini 호출)
```

---

## ⚙️ 실행 방법

### 1. 가상환경 생성 및 활성화
**Windows (Git Bash / MINGW64 기준):**
```bash
cd backend
python -m venv .venv
source .venv/Scripts/activate
```

### 2. 패키지 설치
```bash
pip install -r requirements-dev.txt   # 서버만 돌릴 거면 requirements.txt
```

### 3. 환경 변수
`.env.example` 을 복사해 `.env` 를 만들고 값을 채운다. `.env` 는 절대 커밋하지 않는다.
```bash
cp .env.example .env
```
| 변수 | 설명 |
|---|---|
| `GEMINI_API_KEY` | Gemini API 키 |
| `GEMINI_MODEL_LITE` | 의도 분류·슬롯 추출 (필수). 권장 `gemini-3.5-flash-lite` |
| `GEMINI_MODEL_MAIN` | 답변 생성. 권장 `gemini-3.5-flash`. 비우면 템플릿 답변 |
| `FRONTEND_ORIGINS` | CORS 허용 도메인, 콤마 구분 (배포 시 Vercel 도메인 추가) |
| `SUPABASE_URL`, `SUPABASE_ANON_KEY` | 로그인 검증. **둘 다 비우면 검증을 끈다** (로컬 개발용). 배포 시 필수. service_role 키는 넣지 않는다 |

> 무료 등급은 **모델별 분당 15회** 제한이다. `/chat` 1번 = LITE 1회 + MAIN 1회.
> 한도를 넘으면 재시도하지 않고 바로 `503` 을 돌려준다 (재시도는 한도만 더 쓴다). 발표·시연 전에는 유료 등급 검토.

### 4. 서버 실행
```bash
uvicorn main:app --reload        # http://localhost:8000/docs 에서 API 문서 확인
```
프론트는 vite 프록시로 `/api/*` → `localhost:8000` 으로 붙는다.

점수표 `model/area_scores.json` 은 `feature/model-training` 브랜치에 있다. develop 에 머지되기 전 로컬에서 실제 점수를 보려면
(커밋하지 않고 작업 폴더에만 꺼내기):
```bash
git show origin/feature/model-training:model/area_scores.json > ../model/area_scores.json
```

### 5. 테스트 / 평가
```bash
pytest tests              # 단위·API 테스트 (Gemini 호출 없음)
python eval/run_eval.py   # 의도·슬롯 정확도 (실제 Gemini 호출, 질의 사이 4.5초 → 약 4분, 목표 90%)
```
2026-10-30 `gemini-3.5-flash-lite` 결과: 의도 50/50, 슬롯 40/40.
평가 질의와 프롬프트 예시가 겹치지 않게 한다 (겹치면 점수가 부풀려진다). 평가 질의는 같은 사람이 프롬프트와 함께 쓴 것이라,
팀원·실사용자 질문을 따로 모아 추가하는 것이 좋다.

### 동 조회표 다시 만들기
`data/processed/sangga_labeled_202212_202312.csv` 가 바뀌었을 때만:
```bash
python scripts/build_dong_table.py
```

---

## 🔌 API 계약 (frontend/src/types/api.ts 기준)

### 로그인 (Supabase Auth)
- `/chat` · `/predict` · `/explain` 은 `Authorization: Bearer <Supabase access_token>` 이 필요하다. 없거나 틀리면 `401`, Supabase 에 닿지 못하면 `503`.
- 검증은 Supabase `/auth/v1/user` 에 묻는다 (`auth.py`). 서명 키 종류와 상관없이 동작, 호출당 약 0.1~0.3초.
- `/health` 는 로그인 없이 열려 있다. `auth: false` 면 검증이 꺼진 상태 (배포에서 이러면 안 됨).
- 사용자별 이력 표 `analysis_history` 는 `sql/analysis_history.sql` (프론트가 supabase-js + RLS 로 직접 사용).

### `POST /chat`
요청: `{ message: string, history?: ChatMessage[] }` — 이력은 서버에서도 최근 3턴만 사용
응답:
```ts
{
  intent: 'predict' | 'compare' | 'fact_query' | 'policy' | 'chitchat'
  reply: string                    // 화면에 보여줄 답변 (되묻기·안내 포함, 줄바꿈 \n\n 포함 가능)
  prediction?: PredictResponse     // predict 이고 분석이 끝났을 때 (프론트 결과 카드)
  comparison?: PredictResponse[]   // compare 일 때 동 2~3개. 프론트는 아직 안 씀 (reply 에 비교 내용이 들어 있음)
}
```
- 프론트 `validate.ts` 는 `reply`·`prediction` 만 읽으므로 `intent`·`comparison` 이 추가돼도 깨지지 않는다.
- `fact_query`(F4 Text-to-SQL), `policy`(F5)는 아직 "준비 중" 안내만 한다.
- 면책 문구는 프론트 결과 화면에 있어 응답에 넣지 않는다. 특정 브랜드를 말하면 브랜드 안내 문구를 `reply` 끝에 붙인다.
- `503`: Gemini 설정 누락, 사용량 한도 초과, 재시도 2회 후에도 실패.

### 답변 생성 규칙 (`llm.generate_answer`)
- LLM 에는 점수·평균 대비 차·요인 문장만 준다. `value`(SHAP 값)는 주지 않는다.
- 점수를 확률·생존율(%)로 바꿔 말하지 않고, 요인을 인과로 단정하지 않는다 (데이터팀 serving_guide 주의사항).
- 답변 속 숫자가 도구 결과에 없는 숫자면 그 답변을 버리고 템플릿 답변을 쓴다 (PRD 9장 환각 방지).

### `POST /predict`
요청: `{ dong: string, category: string, franchise?: boolean }` — 동은 행정동으로 확정 가능해야 함(예: `전포1동`), 업종은 동의어 허용, `franchise` 기본 `false`
응답: `PredictResponse` / 동이 모호하거나 지원하지 않는 업종이면 `422`, 그 동에 같은 업종 자리가 5곳 미만이면 `404` (`detail` 에 안내 문구)

### `POST /explain`
조건 분석 페이지(`/simulator`)용. 고른 조건으로 점수와 설명 문장을 함께 받는다.
요청: `/predict` 와 같음 `{ dong, category, franchise? }`. 단 `category` 는 4개가 아니라 **점수표의 업종 전부(38개)** 를 받는다 (그 페이지가 38개를 보여 줌). 점수표 업종명을 그대로 보내면 띄어쓰기도 그대로 맞춘다 (`요리 주점`)
응답:
```ts
{
  prediction: PredictResponse  // /predict 와 같은 값 → 채팅·결과 화면과 점수가 같다
  reply: string                // 점수 설명 (Gemini 답변 모델, 실패하면 템플릿)
}
```
- 동·업종이 이미 정해져 있으므로 질문 해석(Flash-Lite)을 건너뛴다. 1번 = MAIN 1회 (MAIN 실패 시 LITE).
- Gemini 가 안 돼도 `503` 이 아니라 템플릿 답변으로 `200`. 오류 코드는 `/predict` 와 같다 (`422` / `404`).
- 답변 규칙(숫자 환각 검사 등)은 `/chat` 과 같다.

### `PredictResponse` 필드의 실제 의미 (점수표 기준)
| 필드 | 값 |
|---|---|
| `category` | `카페` · `편의점` · `미용실` · `치킨` (모델·데이터와 같은 이름) |
| `score` | 같은 업종·같은 프랜차이즈 설정에서 **동끼리 비교한 백분위** 0~100 (소수 1자리) |
| `diffFromAvg` | `score` − 같은 업종 동 평균 점수 |
| `positives` / `negatives` | `label` = 모델이 만든 요인 문장, `feature` = 피처 키(한글, features.json 기준) |
| `value` | 점수표의 SHAP 값 (자리별 SHAP 평균). 반올림으로 0 이 된 요인은 뺀다. SHAP 값이 없는 예전 점수표면 순위용 임시 값 ±0.03/0.02/0.01 |

`survivalProb` 는 2026-10-31 프론트 계약에서 빠져 응답에 없다 (점수표에 확률이 없음).

### `GET /health`
`{ status: 'ok', llm: boolean, scores: string | null }` — `scores` 는 점수표 모델 버전, `null` 이면 더미 점수

---

## 📝 동 이름 처리 규칙
예측 단위는 **행정동**이다. LLM 이 뽑은 동 이름은 아래 순서로 확정한다.
1. 행정동·법정동 이름 일치 → 행정동이 하나면 확정, 여러 개면 되묻기 (예: `전포동` → 전포1동/전포2동)
2. 구·군 이름 (`해운대`, `수영구`) → 그 구의 대표 동을 예시로 되묻기
3. `동` 을 빼고 말한 경우 (`전포` → `전포동`)
4. 그래도 없으면 "부산 지역만 분석 가능" 안내

별칭(`서면` → `부전동`, `센텀` → `우동` 등)은 `normalize.py` 의 `DONG_ALIASES` 에 추가한다.
