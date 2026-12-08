# TODO — 역할별 할 일

> 처음 기준: `docs/prd.md` v0.1.3 (2026-09-28). **2026-12-07 전체 점검으로 갱신** (origin/develop `ae052ab` 기준, 코드·커밋·브랜치 직접 확인)
> 같은 날 **로컬 develop**에서 고친 것까지 반영 (아직 push 안 함): `score-formula-v2` 병합(`5e8f36f`), `/explain` 배수·등급 답변, 서울 카드 지도 위치
> 주차는 PRD 작성일(2026-09-14) 기준 → **지금 13주차** (PRD 계획 10주는 지남)
> 체크 표시 옆 괄호는 확인한 근거. `~~취소선~~`은 계획이 바뀌어 더 할 필요가 없는 항목.

| 역할 | 담당 | 현재 상태 (12/07) |
|---|---|---|
| A. 데이터·라벨 | 상철님 (kyksc) | 부산+서울 38업종, 관측 2020~2024 전체 연도 표까지 완료. 새 점수 공식(배수·등급) 제안 |
| B. 모델 | 동민님 (yang-dongmin) | T_bc3h(61피처) → T_bc3h_seoul → **T_bc3h_all**(전체 연도) 점수표까지 develop 병합 (PR #13) |
| C. 백엔드·LLM | 토토님 (cecuboiz) | /chat·/predict·/explain, 로그인, 서울·역·별칭, 38업종. 새 점수 공식 브랜치는 **로컬에서만 병합**, 테스트 194개 통과 |
| D. 프론트 | 정훈 (sim) | 7개 화면 + 로그인 + 유동인구·조건 분석(부산·서울). 조건 분석은 배수·등급, 채팅·결과·이력 카드는 0~100점 표시 |

---

## ⚠️ 지금 문제가 될 수 있는 것 (12/07 점검)

### 1. 점수 기준 통일 — 로컬에서 대부분 해결, push·공유 남음
- [x] (로컬) 토토님 `origin/feature/score-formula-v2` 병합 → 백엔드가 `model/t_bc3h_all/`을 읽음. 채팅·결과·AI 설명·골목 점수 모두 조건 분석과 같은 T_bc3h_all (`/health` → `scores: T_bc3h_all`)
- [x] (로컬) `/explain`(조건 분석 AI 설명)은 `ANSWER_STYLE`과 상관없이 배수·등급으로 답함 (`llm.py` `force_risk`, 테스트 3개 추가). 예전엔 카드는 "1.06배 높음", AI는 "10.6점, 평균보다 39.7점 낮다"
- [ ] 위 두 가지 develop push + 토토님께 공유 (토토님 브랜치 코드를 고친 것)
- [ ] 채팅은 아직 0~100점 (`ANSWER_STYLE` 기본 `score`). 배수·등급으로 통일할지 결정 → 하면 `.env`에 `ANSWER_STYLE=risk` + 프론트 `ScoreCard`·`HistoryPage`·`ResultPage`에 등급·배수 표시
- [ ] 자리 20곳 미만 "참고용"이 부산 72%·서울 70%라 답변 대부분에 "참고용" 문장이 붙음 → 문구 유지·축소·카드에만 표시 중 결정
- [ ] Supabase: `backend/sql/supabase_7_scores_risk_columns.sql` 적용 → `build_score_sql.py`로 `model/t_bc3h_all/` 점수 다시 적재 (서비스는 JSON을 읽어 당장 영향 없음)
- [ ] `model/area_scores.json`·`model/alias_scores.json`(T_bc3h_seoul)은 이제 안 읽는 예전 파일 → 정리 여부 결정
- 숫자가 바뀜: 부산 동 점수 평균 13.0점 변동 (전포1동 카페 13.0 → 10.6). 저장된 이력(localStorage)은 예전 점수 그대로

### 2. 테스트셋이 학습에 들어갔다 (발표 때 설명 필요)
- T_bc3h_all은 관측 2020~2024를 전부 학습 → 2024→2025 test가 학습에 포함. 서빙 모델 자체의 성능은 측정할 수 없음
- 그래서 성능은 "같은 설정의 2020~2022 모델 test AUC: 부산 0.6385 · 서울 0.6620"으로 보고하기로 함 (`experiments.md`). 발표 자료·보고서에 이 문장이 빠지면 "test로 학습했다"는 지적을 받을 수 있음
- 마지막 해 라벨(2024→2025)은 폐업신고 일치율 92%로 가장 덜 정확함

### 3. 목표 AUC 미달
- PRD 목표 0.70~0.75 → 최종 val 0.68, test 0.64~0.66. 동 점수만으로는 AUC 0.54~0.55 (서비스가 동 단위라 위치 몫만 남음)
- "지역 정보의 상한이 낮다(같은 동·업종 실제 폐업률을 줘도 0.59)" 근거는 `docs/PROJECT_STATUS.md`에 있음 → 발표에서 목표 재정의 근거로 쓸 것

### 4. 배포 여부 확인 안 됨
- 저장소에 백엔드 배포 설정(Dockerfile·Procfile·render.yaml 등)이 없음. 프론트는 `vercel.json`만 있음
- 배포 시 필수: `SUPABASE_URL`·`SUPABASE_ANON_KEY`(비우면 로그인 검증이 꺼짐 — `backend/README.md`), `FRONTEND_ORIGINS`에 Vercel 주소, 프론트 `VITE_USE_MOCK=false`·`VITE_API_BASE_URL`(배포에선 `/api` 금지), 카카오 JS 키 도메인 등록, Supabase Auth URL 등록
- 프론트 `.env.example` 기본값이 `VITE_USE_MOCK=true` → 배포 환경변수에서 꼭 false로

### 5. 그 밖에
- **"대신동" 질문** (`backend/normalize.py`): 부산 "대신동"은 공식 이름이 아니라(동대신1~3동·서대신1·3·4동) 별칭이 없음 → "대신동"만 치면 서울 법정동 대신동(서대문구 신촌동)으로 답하고, "부산 대신동"은 없다고 함. 법정동→행정동으로 바뀔 때 안내 문장도 없음. 별칭 추가 + 안내 한 줄 필요 (대신동 쪽 피자는 동마다 5곳 미만이라 고쳐도 "데이터 부족")
- **지도 핀 업종 섞임** (`frontend/src/lib/kakaoMaps.ts` `searchPlacesNear`): 카카오 키워드 검색("피자")을 거르지 않아 메뉴·이름에 피자가 들어간 다른 업종도 찍힘. `category_name`으로 거르기 필요 (보류)
- [x] (로컬) 서울 카드 지도 위치: `geocodeDong`이 무조건 "부산 "을 붙여 "부산 서울 서대문구 신촌동" → 주소 검색 실패 → 식당 '철길부산집 신촌점'이 중심이 됐음. 서울 동이면 그대로 검색하도록 수정
- 서울 조건 분석 JSON 6.4MB(`simulator_seoul.json`) + 메인 번들 500KB 넘음 경고 → 첫 화면 느릴 수 있음
- 서울 `/explain` AI 설명은 아직 "준비 중" 처리 (백엔드는 서울 지원, 프론트 카드만 막혀 있음 — 확인 필요)
- 이력은 아직 localStorage만 사용 (Supabase `analysis_history` 표는 만들어 둠). 로그인해도 다른 기기에서 이력 안 보임
- 지도 핀은 카카오 장소 검색 실시간 결과 → 모델 데이터 점포 수와 다를 수 있음 (설명 문구 필요)
- 미병합 브랜치: `feature/all-years-livepop`(상철님 11/26, 생활인구 연도별), `feature/population-viz`(+1 커밋, 이미 cherry-pick됨), `integration`·`llm-chat`·`llm-chat-backend`(10월, 대체됨 → 정리 대상)
- PR #8(alias-area) 닫았는지 확인 (이 환경엔 gh 없음)

---

## 브랜치 현황 (2026-12-07 `git fetch` 기준)

| 브랜치 | develop에 없는 커밋 | 상태 |
|---|---|---|
| `develop` | — | `ae052ab` (PR #12 supabase-reload까지). master는 오래됨 |
| `feature/score-formula-v2` | 4개 (cecuboiz, 11/27~12/05) | **로컬 develop에 병합함** (`5e8f36f`, push 전) — 위 문제 1 |
| `feature/all-years-livepop` | 1개 (kyksc, 11/26) | 데이터 스크립트. 병합 여부 상철님 확인 |
| `feature/population-viz` | 1개 | b868370 cherry-pick됨 → 삭제 가능 |
| `integration`, `feature/llm-chat`, `feature/llm-chat-backend` | 11·7·1개 (10월) | develop이 다른 기준으로 진행됨 → 삭제 가능 |
| 나머지 feature/* | 0개 | 전부 develop에 포함 |

**정리할 것**
- [x] ~~브랜치 이름 규칙 통일~~ → 실제로는 `feature/*`로 운영됨. README 133행(`data/*, model/*…`)만 고치면 됨
- [ ] `scripts/build_franchise.py`·`explore_franchise.py`·`validate_franchise.py`가 develop `scripts/`에 그대로 있음 (중복 정리 안 됨, 급하지 않음)
- [x] `feature/frontend-ui` → develop 병합
- [x] develop 통합 (11/25 전 브랜치 병합 `a103edd`, 이후 PR #9~#13)
- [ ] develop → master 최종 병합 (발표 전)

---

## 0. 팀 전체 결정

- [x] **모집단**: 인허가 연결 점포로 학습·평가 (`model/CLAUDE.md` 결정 사항, `docs/PROJECT_STATUS.md` 2장). 신규 개업 전용 모델은 일반 모델보다 낫지 않음
- [x] **코로나 시기 포함**: 2020~2022 전부 포함 (`notebooks/06_covid_period.ipynb`, 09-30). 결측 2개 피처는 제외
- [x] **추가 피처**: 후보 약 110개 → 순열 중요도로 선택, 건물·병원·비용대비수요 더한 61피처(T_bc3h) 채택 (`experiments.md` 11-05·11-06)
- [x] **점수 정의**: 업종 내 백분위(10-05) → **새 공식 배수·등급**(11-26, 상철님 제안). 백엔드 반영은 로컬 병합까지 (push 전) → 문제 1
- [x] **동 단위 입력 → 점 단위 피처**: 2024-12 자리별 예측 → 동 집계 점수표 (`model/area_scores.json`)
- [x] **프랜차이즈 판별**: 지점명 시드 + 접두 일치 (`franchise_features.py`), 브랜드 통계 피처 추가
- [x] PRD v0.1.3 커밋 (`docs/prd.md`)
- [ ] **PRD 갱신** — 아직 v0.1.3 그대로. 실제와 다른 곳: 업종 4개 → 38개, 부산 → 부산+서울, 지도 react-simple-maps(143행) → 카카오맵·SVG 경계, 점수 정의, 목표 AUC. 발표 전에 바뀐 점 표로 정리 권장

---

## A. 데이터·라벨

**완료**
- [x] 2020-12 ~ 2025-12 스냅샷, train/val/test parquet
- [x] 2022년 이전 인구 KOSIS 보완
- [x] 라벨 보정 1~5차 (재등록·발행 공백·중복 등록·지연 재등록), 폐업신고 일치율 test 92.4%
- [x] 피처 파이프라인, 추세 피처 T-1→T 규칙
- [x] 2020·2021 결측 피처 사유 기록
- [x] 연도별 신규 개업 점포 수 → 모집단 결정 (`experiments.md` 09-29, `population_report.md`)
- [x] 누수 점검 (`docs/data/HISTORY.md` 재검증 — 인허가 시점 규칙 위반 0건, `leakage_checklist.md`는 data-pipeline 브랜치)
- [x] 업종별 생존/폐업 비율 표 공유
- [x] PR #1 병합
- [x] 서울 확장 (행안부 인허가 API, 38업종), 전체 연도 표 `bc3h_all_years.parquet` (933,209행)

**프랜차이즈 피처**
- [x] `지점명` 추가, T 시점 이전 사전, 별칭·블랙리스트·최장 접두 일치
- [x] 업종별 채점 결과 (`docs/data/franchise_review.md`)
- [ ] `scripts/*_franchise.py` 중복 정리 (위 "정리할 것")

**추가 피처** — 아래는 실제로 검증된 것만 체크. 결과는 `experiments.md`·`docs/data/HISTORY.md`
- [x] 스세권·앵커점포 (미채택, 09-30)
- [x] 병의원·학원 수 (미채택 09-30 → 병원 3개는 11-06 T_bc3h에 채택)
- [x] 1층 여부 (미채택, NaN 40~48%)
- [x] 공시지가 (효과 없음, 정적 피처)
- [x] 건축물대장 (건물 15개, T_bc3h 채택)
- [ ] ~~학교 / 경사도 / 주차장·관공서·버스~~ (주변 시설·OSM으로 11-03·11-05 검증, 별도 진행 안 함)
- [ ] ~~검색 트렌드~~, ~~관광객·축제~~ (진행 안 함)
- [x] 카드 소비 데이터: 2023-01~만 제공 → 학습 시점에 없음 (확인 완료)
- [ ] 인스타·통신사 유동인구 제외 사유 발표 자료용 정리 (교수 피드백 대응 근거 `PROJECT_STATUS.md` 5장 7번 있음)

**C와 협업**
- [x] Supabase 스키마·적재 (부산+서울, 점수 24,780행, 11-25 CSV 재적재·검증)

---

## B. 모델

- [x] EDA (`01_eda.ipynb`)
- [x] v0 업종별 평균 / v1 로지스틱 / v2 XGBoost (`02_baseline.ipynb`, 09-29)
- [x] 코로나 시기 비교 + SHAP으로 결측 피처가 코로나 신호인지 확인 (AUC 1.000 → 2개 제외)
- [x] `experiments.md` 버전별 기록 (AUC·폐업 F1)
- [x] v2.1 프랜차이즈 / 추가 피처 실험
- [x] `scale_pos_weight` 계산식 (label 1=폐업으로 바뀐 뒤 기준 포함)
- [x] v3 튜닝 + 백분위 점수 → T_tuned_all(39피처) → T_bc3h(61피처) → T_bc3h_seoul → T_bc3h_all
- [x] 테스트셋 평가 (부산 0.6385 · 서울 0.6620, 2020~2022 학습 모델 기준) — ⚠️ 서빙 모델 T_bc3h_all은 test까지 학습 (문제 2)
- [x] AUC > 0.85 누수 점검 (해당 없음, 최고 0.68)
- [x] SHAP 상위 긍정/부정 요인 3개 (`pred_contribs`, `model/predict.py`)
- [x] 피처 → 사람이 읽는 문장 (`FEATURE_TEXT`)
- [x] 모델·`features.json` 저장 (`model/t_bc3h_all/` 등)
- [x] 별칭 구역 점수표 T_bc3h_seoul로 재생성 (789d659) — 백엔드 교체 시 `t_bc3h_all/alias_scores.json` 사용
- [x] 서빙을 T_bc3h_all로 교체 — score-formula-v2가 백엔드 경로를 `model/t_bc3h_all/`로 바꾸는 방식 (로컬 병합). `model/` 기본 파일은 예전 것으로 남음 → 정리 여부만 결정

---

## C. 백엔드·LLM

- [x] FastAPI 골격, `/predict`·`/chat`·`/explain`·`/health`
- [x] Gemini 연결 (`google-genai`), `.env` 분리, CORS (`FRONTEND_ORIGINS`)
- [x] 의도 분류·슬롯 추출·되묻기·범위 밖 안내
- [x] 업종 동의어 (38업종 일상어 매핑, 2c267b0), 동 이름 정규화 (부산·서울, 지하철역, 별칭 구역, 법정동 → 행정동 여러 개)
- [x] 답변 생성 규칙(도구 결과만 근거), 면책·브랜드 문구
- [x] 이력 3턴, 재시도·시간 예산 (의도 8초·답변 18초)
- [x] 점수표 로드 (서버 시작 1회). ~~실시간 모델 + SHAP~~ → 점수표 방식으로 바뀜
- [x] `compare` 의도 (여러 동 묶어서 답변)
- [x] Bearer 로그인 검증 (Supabase)
- [x] 대화 평가 질의 56개 + `eval/run_eval.py` — **실행 결과(정확도 %)는 저장소에 기록 없음** → 발표용으로 한 번 돌려서 기록 필요
- [x] 테스트 194개 통과 (12/07 로컬, 병합 + `/explain` 수정 후)
- [x] (로컬) **새 점수 공식 병합** (`feature/score-formula-v2`) + `/explain` 배수·등급 고정 — push 남음, 문제 1
- [ ] "대신동" 별칭·법정동 안내 문장 (문제 5)
- [ ] F4 Text-to-SQL `/query` — `main.py` 269행 TODO 그대로. 일정상 제외 여부 결정 필요
- [ ] 백엔드 배포 + 주소를 프론트에 전달 — 문제 4
- [ ] ~~F5 RAG~~ (P3, 진행 안 함)

---

## D. 프론트

**완료** (이전 항목 포함)
- [x] 라우팅·디자인·채팅 UI·꽃 연출·이력·비교·결과·지도·SHAP 막대·방어 코드·더미 응답·면책 문구
- [x] C와 응답 계약 확정 + 실제 백엔드 연결 (validate.ts로 검사)
- [x] 로그인 (이메일·구글 OAuth, 비밀번호 재설정, 콜백 페이지)
- [x] 유동인구 페이지 (부산·서울, 행정동 경계 지도)
- [x] 조건 분석 페이지 (38업종, 부산·서울, AI 분석 카드, 새 점수 공식 등급 색)
- [x] 여러 동 답변을 동마다 결과 카드로 (1112407)
- [x] 홈 메뉴에 유동인구·조건 분석 (2b5f577)
- [x] 빌드 통과 (12/07 직접 실행, 500KB 청크 경고만)

**남은 일**
- [ ] 채팅 `ScoreCard`·`HistoryPage`·`ResultPage`에 등급·배수 표시 (백엔드 응답엔 이미 `ratio`·`grade`가 옴, 채팅 배수·등급 통일 결정 후) — 추천: 등급 크게, 배수 한 줄 아래, 폐업 확률 %는 "자세히" 안에
- [x] (로컬) 서울 카드 지도 위치 (`geocodeDong`, 문제 5)
- [ ] 지도 핀 업종 거르기 (`category_name`, 보류)
- [ ] 모바일 화면 점검 (기록 없음)
- [ ] Vercel 배포 + 환경변수 (문제 4)
- [ ] ~~채팅 compare → 비교 화면 직접 연결~~ → 채팅 안에 동마다 카드로 대체됨. 필요하면 카드에 "비교하기" 버튼만
- [ ] Text-to-SQL 결과 표시 (백엔드 F4 결정에 따름)
- [ ] 지도 핀 = 카카오 실시간 결과라는 안내 문구 (또는 모델 데이터 좌표로 교체)
- [ ] 서울 AI 설명 카드 열기 (백엔드 서울 `/explain` 지원 확인 후)
- [ ] 이력 Supabase(`analysis_history`) 연동 — 시간 없으면 localStorage 유지로 결정
- [ ] 서울 조건 분석 JSON 6.4MB 줄이기 (선택)
- [ ] 안 쓰는 코드 삭제: `index.css` 190행 `logo-float`, `assets/bizu-wordmark.webp` (아직 남아 있음)

---

## 일정 체크 (PRD 12장, 10주 계획)

| 주 | 목표 | 상태 (12/07) |
|---|---|---|
| 1 | 데이터 확보, 11장 결정 | 완료 |
| 2 | 수집·DB | 완료 (Supabase 부산+서울) |
| 3 | 라벨 | 완료 (5차 보정) |
| 4 | 더미 E2E | 완료 |
| 5 | 학습셋 | 완료 |
| 6 | 베이스라인·추가 피처 | 완료 |
| 7 | SHAP·통합 | 완료 |
| 8 | 튜닝·테스트셋·대화 평가 | 튜닝·테스트 완료 · 대화 평가 결과 기록 없음 |
| 9 | 통합테스트·배포 | 점수 공식 통일은 로컬 완료(push 전) · **배포 남음** |
| 10 | 발표 | 준비 중 (PRD 갱신·성능 설명 정리 필요) |
