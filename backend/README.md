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
  sql/               Supabase SQL Editor 에서 실행하는 SQL (analysis_history, 부산+서울 데이터 표 다시 만들기)
  scripts/build_score_sql.py  모델 점수표 → dong_prediction_scores 에 넣는 SQL
  llm.py             Gemini 호출(재시도 2회, 429 즉시 포기, 답변 모델 실패 시 Flash-Lite 로 답변), 의도·슬롯 추출, 답변 생성 + 숫자 환각 검사, 같은 질문 기억
  quick_parse.py     간단한 질문('전포1동 카페 어때?')은 Gemini 분석 없이 바로 푼다 (아래 답변 속도)
  normalize.py       업종 일상어 → 점수표 업종(38개), 동 이름 → 행정동 확정 (부산·서울)
  predictor.py       점수표 로드 → PredictResponse 로 변환 (파일 없으면 더미). model/t_bc3h_all/{busan,seoul}/area_scores.json,
                     골목 model/t_bc3h_all/alias_scores.json (전체 연도 모델 T_bc3h_all + 새 점수 공식, 2026-11-26)
  data/busan_dongs.json      부산 행정동 206개 조회표 (scripts/build_dong_table.py 로 생성)
  data/seoul_dongs.json      서울 행정동 426개·법정동 464개 조회표 (scripts/build_seoul_dong_table.py, Supabase stores 에서)
  data/station_aliases.json  지하철역 384곳 → 주변 행정동 (scripts/build_station_aliases.py)
  scripts/build_dong_table.py, scripts/build_seoul_dong_table.py, scripts/build_station_aliases.py
  tests/             pytest (Gemini 는 가짜 클라이언트로 대체 → API 비용 없음)
  eval/              대화 평가 질의 56개(서울·역 6개 포함) + 실행 스크립트 (실제 Gemini 호출)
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
| `ANSWER_STYLE` | `/chat` 답변 형식. 비우거나 `score` = 0~100 점수 (채팅 결과 카드와 같게, 기본). `risk` = 배수·등급 (카드도 바꾸기로 하면). `/explain` 은 이 값과 상관없이 항상 배수·등급 |
| `SUPABASE_URL`, `SUPABASE_ANON_KEY` | 로그인 검증. **둘 다 비우면 검증을 끈다** (로컬 개발용). 배포 시 필수. service_role 키는 넣지 않는다 |

> 무료 등급은 **모델별 분당 15회** 제한이다. `/chat` 1번 = LITE 1회 + MAIN 1회 (간단한 질문은 MAIN 1회만, 아래).
> 한도를 넘으면 재시도하지 않고 바로 `503` 을 돌려준다 (재시도는 한도만 더 쓴다). 발표·시연 전에는 유료 등급 검토.

#### 답변 속도 (2026-12-07 측정·개선)
`/chat` 시간은 **거의 전부 Gemini** 다 (점수 찾기·동 이름 처리 등 서버 일은 0.0초). 느린 이유는 세 가지였다.
1. Gemini 를 두 번 부른다: 질문 분석(Flash-Lite) **1.3~6.5초** + 답변(Flash) 1.6~5.3초
2. 무료 등급이라 한 사람이 연달아 물어도 `429`(한도)·`503`(과부하)이 난다. 503 이면 Flash 를 3번 다시 보내 4~10초를 버렸다
3. Flash 가 막히면 기한(13초)까지 기다린 뒤에야 Flash-Lite 로 넘어갔다

고친 것
- **간단한 질문은 Gemini 분석 없이** (`quick_parse.py`): 낱말이 전부 동·업종·정해 둔 말일 때만
  ('전포1동 카페 어때?', '강남역 치킨집', '전포1동이랑 부전2동 카페 비교'). 숫자·통계·프랜차이즈·브랜드·모르는 낱말·'한식' 같은 묶음 말이 있으면 예전처럼 Gemini.
  평가 질의 59개 중 19개를 바로 풀었고 틀린 것 0개. → 호출 2번 → 1번 (한도도 절반)
  - 이전 대화가 있어도 동·업종을 다 말한 질문은 바로 푼다 ('hi' 다음 '서울 역삼동 카페'). 앞에서 사용자가 프랜차이즈·가맹·브랜드를 말했으면 그 조건이 이어지므로 Gemini (2026-12-08)
- **기한** (2026-12-08 배포 후 조정): 질문 분석 **12초**(넘으면 503), 답변 **15초**(넘으면 템플릿 답변). 프론트 30초 안. 배포 첫날 같은 분석이 0.9초~8초 넘게 들쭉날쭉해 8초 기한에서 503 이 났다
- 답변 Flash 가 **503 이면 다시 보내지 않고 바로 Flash-Lite**, Flash 는 **7초**(`FLASH_MAX_S`) 넘으면 Flash-Lite 로
- **같은 질문은 기억**(`llm._cache`, 6시간, 512개): 같은 프롬프트면 Gemini 를 부르지 않는다 (시연에서 같은 질문 반복). 서버를 다시 켜면 비워짐
- 결과 (같은 질문 5개): Flash 가 정상일 때 **6.6~9.2초 → 3.0~4.5초**. Gemini 가 503·429 를 내는 순간은 여전히 느릴 수 있다 → 근본 해결은 유료 등급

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
2026-11-17 (서울 질의 6개 추가 후): 의도 54/56, 슬롯 44/46. 틀린 2건은 둘 다 Gemini 503(과부하)으로 호출 실패.
**2026-12-07 (발표용 최종, 38업종 프롬프트·T_bc3h_all)**: 의도 **54/56 (96.4%)**, 슬롯 **46/46 (100%)**.
틀린 2건(#39 정책자금, #44 날씨)은 Gemini 호출 실패(무료 등급 503·429)이고, 응답이 온 질의는 전부 정답.
(평가는 `analyze_user_input` 을 바로 부르므로 `quick_parse` 생략 경로와 상관없다. quick_parse 는 같은 질의 중 19개를 바로 풀고 틀림 0)
채점은 동 이름을 풀어서 비교한다 (`전포` 와 `전포동` 은 같은 전포1·2동 묶음이라 같은 답).
평가 질의와 프롬프트 예시가 겹치지 않게 한다 (겹치면 점수가 부풀려진다). 평가 질의는 같은 사람이 프롬프트와 함께 쓴 것이라,
팀원·실사용자 질문을 따로 모아 추가하는 것이 좋다.

### 동 조회표 다시 만들기
`data/processed/sangga_labeled_202212_202312.csv` 가 바뀌었을 때만:
```bash
python scripts/build_dong_table.py
```
서울 표는 모델 행정동 목록(`model/t_bc3h_seoul/seoul/dongs.json`, T_bc3h_all도 같은 동·업종 조합)이 바뀌었을 때만. 서울 원본이 git 에 없어서
Supabase `stores`(서울, 2025-12)에서 좌표·점포 수·법정동을 읽는다 (`.env` 의 anon 키, 읽기만. 약 3분):
```bash
python scripts/build_seoul_dong_table.py
```

### Supabase 데이터 표 (Text-to-SQL 용, 부산+서울)
상철님 zip(`supabase_busan_seoul_*.zip`)의 CSV 5개 + 모델 점수표. 모든 표 맨 앞에 `city`('부산'/'서울'). 2026-11-16 적재·검증 완료.
1. `sql/supabase_1_check.sql`: 지울 표 6개 확인 (`analysis_history`·`profiles` 는 남김). 결과 B 가 비어 있어야 한다
2. `sql/supabase_2_rebuild.sql`: 6개 표를 지우고 다시 만든다 (한 트랜잭션)
3. CSV 넣기: **대시보드 "Import data from CSV" 는 큰 파일에서 한글이 몇 행씩 깨진다** (행 수는 맞게 나와서 눈치채기 어렵다. stores 570행·closure_stats 23행 발생).
   대시보드로 넣었다면 넣은 뒤 원본 CSV 와 한 행씩 비교해 깨진 행을 다시 넣는다:
   ```bash
   python scripts/verify_supabase_csv.py <CSV 폴더>   # 표마다 깨진 행·빠진 행 수. 있으면 sql/_fix/supabase_fix.sql 생성
   ```
   만든 SQL 을 SQL Editor 에서 실행하고 스크립트를 다시 돌려 모두 0 인지 확인한다 (깨진 글자가 아닌 차이면 표를 다시 만들라고 알려 준다)
4. `sql/supabase_3_verify.sql`: 도시별 행 수 확인

CSV 만 고쳐서 다시 넣을 때 (표 정의는 같음, 2026-11-25 상철님 11-24 정리본으로 실행·검증 완료):
`sql/supabase_6_empty_data_tables.sql` 로 데이터 표 5개만 비우고 (점수표·로그인 표는 그대로) 3·4번을 다시 한다.
이때도 대시보드 import 로 한글이 깨졌다 (stores 588행, closure_stats 30행, dong_population 1행) → 위 스크립트로 고침

`dong_prediction_scores` 는 점수표 모양으로 바꿨다 (`sql/supabase_5_scores_table.sql`): 프랜차이즈 여부별 점수가 2개라 `franchise` 를 기본키에 넣고,
`grid_count` → `sites`(자리 수), `survival_prob` 는 뺐다. 모델이 바뀌면 SQL 을 다시 만들어 번호 순서대로 SQL Editor 에서 실행한다
(도시마다 첫 파일이 그 도시 행을 먼저 지운다. 나온 SQL 은 커밋하지 않는다):
```bash
python scripts/build_score_sql.py ../model/t_bc3h_all/busan/area_scores.json ../model/t_bc3h_all/seoul/area_scores.json --out sql/_scores
```
새 점수 공식(2026-11-26) 열(`closure_risk`·`industry_avg`·`ratio`·`grade`·`reference`·`live_pop`·`live_pop_level`)은
`sql/supabase_7_scores_risk_columns.sql` 로 한 번 더한 뒤 위 SQL 을 넣는다
`score` 는 같은 도시·업종·프랜차이즈 설정 안 동 백분위라 도시끼리, 업종끼리는 비교할 수 없다.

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
  prediction?: PredictResponse     // 동 1곳을 분석했을 때 (프론트 결과 카드)
  comparison?: PredictResponse[]   // 동 2곳 이상일 때 점수가 있는 동 전부. 프론트는 아직 안 씀 (reply 에 내용이 들어 있음)
  noDataDongs?: string[]           // 동 2곳 이상일 때 점수가 없는 동 (같은 업종 자리 5곳 미만 = 데이터 부족). 없으면 []
}
```
- 동 2곳 이상 = 사용자가 여러 동을 말했거나, `대연동` 처럼 여러 행정동으로 나뉜 법정동을 말한 경우 (아래 동 이름 처리 규칙). 이때 `intent` 는 `compare`.
- 점수가 없는 동이 섞여도 나머지 동은 정상으로 답하고, 없는 동은 `noDataDongs` 와 `reply` 에 "데이터 부족"으로 남긴다. 전부 없으면 `comparison` 없이 안내 문구만.
- 프론트 `validate.ts` 는 `reply`·`prediction` 만 읽으므로 `intent`·`comparison`·`noDataDongs` 가 추가돼도 깨지지 않는다.
- `fact_query`(F4 Text-to-SQL), `policy`(F5)는 아직 "준비 중" 안내만 한다.
- 면책 문구는 프론트 결과 화면에 있어 응답에 넣지 않는다. 특정 브랜드를 말하면 브랜드 안내 문구를 `reply` 끝에 붙인다.
- `503`: Gemini 설정 누락, 사용량 한도 초과, 재시도 2회 후에도 실패.

### 답변 생성 규칙 (`llm.generate_answer`)
- LLM 에는 점수·평균 대비 차·요인 문장만 준다. `value`(SHAP 값)는 주지 않는다.
- 점수를 확률·생존율(%)로 바꿔 말하지 않고, 요인을 인과로 단정하지 않는다 (데이터팀 serving_guide 주의사항).
- `/chat` 답변 형식은 `.env` 의 `ANSWER_STYLE` (2026-12-03: 채팅 카드가 점수를 보여 줘서 기본은 점수).
  `/explain`(조건 분석)은 카드가 배수·등급을 보여 주므로 `ANSWER_STYLE` 과 상관없이 항상 배수·등급 (`force_risk=True`, 2026-12-07).
  점수로 답할 때도 새 점수표의 `reference`(자리 20곳 미만)면 "자리가 N곳뿐이라 참고용" 이라고 밝힌다
- `ANSWER_STYLE=risk`(또는 `/explain`) 이고 **새 점수 공식(배수·등급)** 점수표면 LLM 에 `ratio`·`grade`·`sites`·`reference`·`livePopLevel` 만 주고 0~100 `score`·폐업 확률 값은 주지 않는다.
  "업종 평균의 1.06배로 '높음' 등급" 처럼 말하고, 자리 20곳 미만(`reference`)이면 "참고용" 이라고 꼭 말한다.
  생활인구는 점수 계산에 안 들어가서 이유로 쓰지 않는다. 템플릿도 같은 형식 (여러 동이면 배수가 낮은 순서)
  예전 점수표(새 필드 없음)면 예전처럼 점수로 답한다 (테스트 샘플)
- 답변 속 숫자가 도구 결과에 없는 숫자면 그 답변을 버리고 템플릿 답변을 쓴다 (PRD 9장 환각 방지).
- 동이 2곳 이상이면 점수가 있는 동·데이터 부족 동 이름이 답변에 **하나라도 빠지면** 그 답변을 버리고 템플릿 답변을 쓴다 (템플릿은 동 개수와 상관없이 전부 나열).
  서울 동은 `서울 강남구 신사동` 또는 `강남구 신사동` 으로 말하면 된다.
- 부산 동과 서울 동이 같이 나오면 점수는 도시 안 순위라 **도시끼리 비교하지 않는다**: 프롬프트 규칙, 템플릿은 도시별로 따로 나열,
  `reply` 끝에 "부산 점수와 서울 점수는 서로 직접 비교할 수 없어요" 안내.

### `POST /predict`
요청: `{ dong: string, category: string, franchise?: boolean, city?: '부산' | '서울', gu?: string }` — 동은 행정동으로 확정 가능해야 함(예: `전포1동`), 업종은 동의어 허용, `franchise` 기본 `false`
- 서울은 같은 동 이름이 여러 구에 있어서 (`신사동`: 강남구·관악구) `city: '서울', gu: '강남구'` 를 같이 보내거나 `dong: '서울 강남구 신사동'` 으로 보낸다. 없으면 `422` 되묻기
응답: `PredictResponse` / 동이 모호하거나 지원하지 않는 업종이면 `422`, 그 동에 같은 업종 자리가 5곳 미만이면 `404` (`detail` 에 안내 문구)
동 하나만 돌려주므로 `대연동` 처럼 여러 행정동으로 나뉜 법정동도 `422` (소속 행정동을 `detail` 에 나열).

### `POST /explain`
조건 분석 페이지(`/simulator`)용. 고른 조건으로 점수와 설명 문장을 함께 받는다.
요청: `/predict` 와 같음 `{ dong, category, franchise?, city?, gu? }` (서울 동은 `city`·`gu` 를 같이). 단 `category` 는 4개가 아니라 **점수표의 업종 전부(38개)** 를 받는다 (그 페이지가 38개를 보여 줌). 점수표 업종명을 그대로 보내면 띄어쓰기도 그대로 맞춘다 (`요리 주점`)
응답:
```ts
{
  prediction: PredictResponse  // /predict 와 같은 값 → 채팅·결과 화면과 점수가 같다
  reply: string                // 배수·등급 설명 (Gemini 답변 모델, 실패하면 템플릿). 예전 점수표면 점수로
}
```
- 동·업종이 이미 정해져 있으므로 질문 해석(Flash-Lite)을 건너뛴다. 1번 = MAIN 1회 (MAIN 실패 시 LITE).
- Gemini 가 안 돼도 `503` 이 아니라 템플릿 답변으로 `200`. 오류 코드는 `/predict` 와 같다 (`422` / `404`).
- 답변 규칙(숫자 환각 검사 등)은 `/chat` 과 같다.

### `PredictResponse` 필드의 실제 의미 (점수표 기준)
| 필드 | 값 |
|---|---|
| `dong` | 부산 `전포1동` (예전과 같음) / 서울 `서울 강남구 신사동` (같은 이름이 여러 구·도시에 있어 도시·구를 붙인 id) / 골목 구역이면 구역 이름 |
| `city` | `부산` · `서울`. 프론트 지도 검색·표시용 |
| `category` | `카페` · `편의점` · `미용실` · `치킨` (모델·데이터와 같은 이름) |
| `score` | 예전 화면 호환용 동 순위 0~100 (높을수록 안전). 2026-11-26 부터 보여 줄 값은 아래 `ratio`·`grade` |
| `diffFromAvg` | `score` − 같은 도시·업종 동 평균 점수 (호환용) |
| `closureRisk` | 1년 안 폐업 위험 0~1. `(자리 수 × 동 평균 예측 폐업률 + 20 × 업종 평균) ÷ (자리 수 + 20)` — 자리가 적으면 업종 평균 쪽으로 당김 |
| `industryAvg` | 같은 도시·업종 평균 폐업 위험 |
| `ratio` | `closureRisk ÷ industryAvg`. 1보다 작으면 업종 평균보다 덜 위험. 도시마다 자기 도시 평균 대비라 부산·서울끼리 비교하지 않는다 |
| `grade` | 폐업 위험 등급 `매우 낮음`·`낮음`·`보통`·`높음`·`매우 높음` (ratio 경계 0.8 / 0.95 / 1.05 / 1.2) |
| `sites` / `reference` | 점수를 낸 같은 업종 자리 수 / 20곳 미만이면 `true` (참고용) |
| `livePop` / `livePopLevel` | 생활인구 일평균(2024) / `많음`·`보통`·`적음`. 점수에는 안 섞은 참고 정보 (골목 구역은 없음) |
| `positives` / `negatives` | `label` = 모델이 만든 요인 문장, `feature` = 피처 키(한글, features.json 기준) |
| `value` | 점수표의 SHAP 값 (자리별 SHAP 평균). 반올림으로 0 이 된 요인은 뺀다. SHAP 값이 없는 예전 점수표면 순위용 임시 값 ±0.03/0.02/0.01 |

`survivalProb` 는 2026-10-31 프론트 계약에서 빠져 응답에 없다 (점수표에 확률이 없음).

### `GET /health`
`{ status: 'ok', llm: boolean, scores: string | null, seoul: boolean, auth: boolean }` — `scores` 는 점수표 모델 버전, `null` 이면 더미 점수.
`seoul: false` 면 서울 점수표가 없어 서울 동은 데이터 부족으로 답한다

---

## 📝 동 이름 처리 규칙
예측 단위는 **행정동**이다 (부산·서울). LLM 이 뽑은 동 이름은 아래 순서로 확정한다.
앞에 도시(`서울`, `부산광역시` 등)·구(`강남구`, `강남`)를 붙여 말하면 그 범위 안에서만 찾는다 (`서울 강남구 신사동`).
1. 행정동·법정동 이름 일치
   - 행정동이 하나면 확정. 행정동 이름과 같은 법정동도 그 행정동 하나 (`초읍동`, `좌천동`)
   - 같은 구 안 여러 행정동으로 나뉜 법정동이면 **되묻지 않고 소속 행정동 전부 분석** (`대연동` → 대연1·3·4·5·6동 5곳, `연산동` → 8곳). 상위 몇 곳만 고르지 않는다.
     여러 행정동으로 나뉜 법정동은 `busan_dongs.json` 기준 56개, 그중 55개가 이 경우
   - 구가 다른 동명이동은 다른 동네라 되묻기 (`송정동` → 해운대구 송정동 / 강서구 녹산동). `강서구 송정동` 처럼 구를 말하면 확정
   - 동네 3곳 제한(`MAX_COMPARE_DONGS`)은 사용자가 말한 동네 수만 센다. 법정동을 펼친 행정동 수는 세지 않는다 (`대연동이랑 전포동` → 7곳)
   - **서울·부산 사이, 서울 안 여러 구에 같은 이름이 있으면 되묻기**: `신사동` → 서울 강남구·관악구 신사동(+ 법정동 신사동이 걸친 압구정동, 은평구 신사1·2동),
     `중앙동` → 부산 중구 / 서울 관악구. 도시·구를 붙여 말하면 확정 (`강남구 신사동`, `부산 중앙동`). 서울에만 있는 이름은 도시 없이도 확정 (`역삼1동`, `명동`)
   - 서울 법정동도 같은 규칙 (`역삼동` → 서울 강남구 역삼1·2동 전부). 부산 별칭(`서면` 등)은 `서울 ○○` 으로 물으면 쓰지 않는다
   - 법정동 이름으로 물었는데 이름이 다른 행정동 하나로 풀리면 (`용두동` → 서울 동대문구 용신동) 답변 앞에 "○○은 행정동 △△에 속해 있어 △△ 기준으로" 라고 밝힌다
   - 옛 이름 `대신동` → 부산 동대신1~3동·서대신1·3·4동 (1957년 동·서대신동으로 나뉨, 별칭). 서울 법정동 대신동은 `서울 대신동` 으로
   - `성수동1가`·`성수동2가` 처럼 '가' 로 나뉜 법정동은 앞부분 이름으로도 찾는다 (`성수동` → 성수1가1·2동, 성수2가1·3동, 부산 `동대신동` → 동대신1~3동).
     같은 이름의 행정동·법정동이 따로 있으면 그쪽이 우선
2. 구·군 이름 (`해운대`, `수영구`, `강남`) → 그 구의 대표 동을 예시로 되묻기. `중구`·`강서구` 처럼 두 도시에 다 있는 구는 도시도 같이 되묻기
3. `동` 을 빼고 말한 경우 (`전포` → `전포동`)
4. 그래도 없으면 "부산과 서울 지역만 분석 가능" 안내

0-1. (0 다음) **지하철역** (`강남역`, `서면역`, `홍대입구역`) → 역이 있는 행정동 + 역에서 100m 안에 경계가 있는 이웃 동 (`data/station_aliases.json`, 부산·서울 384곳)
   - 같은 도시 안이면 구가 달라도 같은 역 상권이라 되묻지 않고 전부 분석 (`강남역` → 역삼1동·서초2동·서초4동). 두 도시에 같은 역 이름(`시청역`)은 도시를 되묻기
   - 역 좌표는 Supabase `subway_stations`, 경계는 부산 `busan_dong_boundary.geojson`·서울 `frontend/public/data/seoul_dong_paths.json`(정훈님 지도, 역투영 오차 약 45m).
     다시 만들기: `python scripts/build_station_aliases.py` (simulator 브랜치가 머지되기 전에는 `--seoul-paths` 로 파일 위치를 준다)

서울은 역이 아닌 거리·상권 별칭이 아직 없다 (`홍대`, `가로수길` 등은 찾지 못함 → 4번 안내. `성수`·`이태원` 은 3번 규칙으로 법정동을 찾음). 필요하면 `DONG_ALIASES` 처럼 근거를 달아 추가한다.

0. (1보다 먼저) 거리·상권 별칭 → 그 지역이 **실제로 걸친 행정동 전부** (`normalize.py` 의 `DONG_ALIASES`)
   - `해리단길` → 우1동, `전리단길` → 전포1·2동, `망미단길` → 수영동·망미1·2동, `광안리` → 광안2동·민락동, `센텀` → 우2동·재송1동 등 50여 개
   - 공식 경계가 없는 이름이라 출처(부산시·구청·비짓부산·언론)가 말하는 도로·랜드마크 좌표를 행정동 경계(2026-07)에 대조해 정했다. 걸친 동은 빼지 않는다
   - 답변 맨 앞에 어느 동 기준인지 밝힌다 (`'해리단길'은(는) 우1동 기준으로 분석했어요.`). `/predict` 는 동 하나만 돌려주므로 여러 동에 걸친 별칭은 되묻는다
   - 새 별칭은 띄어쓰기·가운뎃점을 뺀 이름으로 추가하고 근거를 주석으로 남긴다. 없는 행정동을 쓰면 서버 시작 시 바로 에러
   - **골목형 별칭 7곳은 구역 점수로 답한다** (해리단길·전포카페거리(전리단길)·깡리단길·부리단길·망미단길·하리단길·의리단길).
     동 전체가 아니라 그 구역 안 가게 자리만으로 매긴 점수 (`model/alias_scores.json`, 구역 모양 `backend/data/alias_areas.geojson`).
     동 점수와 같은 잣대(같은 업종 동 중앙값 사이 순위)라 바로 비교된다. 응답의 `dong` 자리에 구역 이름이 들어간다
   - 구역 안 같은 업종 자리가 10곳 미만이면 "표본이 적어 ○○동 점수로 답합니다" 라고 밝히고 동 점수로 답한다
   - 구역 점수표의 모델 버전이 동 점수표와 다르면 쓰지 않는다 (재학습 후 `scripts/build_alias_scores.py` 를 다시 돌리지 않은 경우)
