# 통합 실험 폴더 (프론트 + 백엔드 + 최신 모델)

feature/frontend-ui + feature/llm-chat + feature/model-training 을 합친 뒤, 백엔드가 데이터팀 J_best 모델을 실제로 부르도록 바꾼 것.
원본 저장소(feature/data-pipeline, C:/busanAi)의 scripts/·data/를 BUSANAI_DATA_ROOT로 읽는다.

## 2026-10-31: 서비스 모델을 J_best에서 T_tuned_all로 교체 (아래 "바뀐 점" 이하는 J_best 때 기록이라 모델 이름만 읽을 것)
- 모델: `data/processed/versions/T_tuned_all/models_all_years` (동민님 38업종 학습, 피처 39개, 시드 3개 평균). 서비스 업종은 기존 4개 그대로.
  같은 검증 가게 14,202곳(기존 4업종)에서 AUC 0.6814 vs J_best 0.6732, 차이 +0.0082 [+0.0019, +0.0148] (쌍체 부트스트랩 1,000회, 유의). PR-AUC 0.1412, 최대 F1 0.2176.
  (T_tuned 4업종 모델은 0.6782. 38업종 전체 AUC는 0.6688이고 서비스 기준과 모집단이 다르다.)
- predictor.py: 모델 경로·범주 목록을 features.json에서 읽는다(`compare_versions` 의존 제거). `model_input()`이 추세 백분위와 파생 4개
  (동종업종비중, 시설면적·영업연수·동종업종수의 같은 업종 안 백분위)를 학습 때와 같은 방식으로 만든다.
  이동·매출 파생 4개(이동_대_인구비 등)는 이 모델 학습 데이터에서 전부 결측이라 서빙도 결측으로 둔다 (정적 2022·2023 데이터는 쓰지 않는다).
  이유 표시에서는 파생 피처의 SHAP 기여를 원래 피처(영업연수·면적·동종업종수·밀도)에 합친다.
- build_model_ref.py (새) -> model_ref.json: 파생 백분위의 기준 분포(38업종 학습 parquet의 test 스플릿), 업종별 면적·영업연수 중앙값.
  학습 parquet 위치는 BUSANAI_TRAIN_DIR (기본 C:/busanAi-ext/data/processed). 편의점은 학습에서 면적이 95% 비어 있어 면적 기본값을 비운다.
- 다시 만든 것: service_ref.json (206개 행정동 x 4업종, 2분), store_ref.json (build_store_ref.py). 순서: build_model_ref -> build_store_ref -> build_service_ref.
- 검증: 점포 150곳(브랜드 연결 없음)에서 서빙 경로와 학습 parquet 경로의 예측 상관 0.987 (평균 절대 차이 0.007). 시험은 BUSANAI_PERIOD=202412.
- xgboost 3.2.0 고정. 영업연수를 바꾸면 점수가 오른다(카페 한 곳에서 1.5년 17점, 모름 54점, 10년 68점을 확인. J_best는 0년 85, 3년 82, 10년 88로 비단조였다. 여러 점포에서 단조성을 전부 확인하지는 않았다).
- 한계: 38업종 전체를 서비스에 내는 것은 하지 않았다 (업종 별칭, 프론트 목록, 새 업종 브랜드·업종경기 매핑, 라벨 보정 검수가 먼저). 브랜드 기준표(service_ref_brand.json)는 요청 때 만들어지는 캐시이고 새 모델로 다시 검증하지 않았다.

## 바뀐 점
- backend/predictor.py (새): (동, 업종, 브랜드) -> 프론트 PredictResponse. J_best 32개 피처, 격자 평균 SHAP 이유.
- backend/build_service_ref.py (새): 부산 192개 동 x 4업종 점수 기준표 -> service_ref.json (3분)
- backend/main.py: 하드코딩 제거. /chat 이 모델을 호출, /predict /brands /dongs 추가. history 받음. 키가 없으면 규칙 기반 분석.
- 업종 이름은 모델 기준 4개(카페, 치킨, 편의점, 미용실). "치킨전문점" 등은 별칭으로 흡수.
- 프론트는 코드 변경 없음(응답 계약 그대로). frontend/.env 에 VITE_USE_MOCK=false.

## 2026-10-14 추가: 서빙 두 모드
- **점포 지정 모드(주력, 기존 점포 진단)** `POST /predict/store` {category, lat, lon, tenure_years, area?, brand?, store_id?}: 점포 한 곳의 좌표·영업연수·면적으로 1회 추론. 점수 = 같은 업종 기존 점포(2024-12 연결 점포) 폐업 확률 분포에서 더 위험한 점포의 비율 (`store_ref.json`, `build_store_ref.py`). 행정동은 좌표로 정해진다. 이유에는 영업연수·면적도 나온다.
- **동 탐색 모드(보조)** `POST /predict`, `/chat`: 법정동("대연동")이 여러 행정동이면 행정동별 점수를 `byAdminDong`으로 주고 대표(점포 가장 많은) 행정동의 이유를 보여 준다. 기준표는 행정동 206곳 기준(`service_ref.json`, `build_service_ref.py`).
- 이유 표시에서 동점포증감률·업종점포증감률(추세)은 뺐다. 모델에서 가게 수 감소가 생존 쪽으로 읽혀 직관과 반대이기 때문이다 (모델 입력에는 그대로 있다).
- 검증: 브랜드 연결 없는 점포 150개에서 점포 지정 경로 예측과 학습 파일 예측의 상관 0.949 (평균 절대 차이 0.014). 브랜드가 있는 점포는 브랜드 이름을 주어야 같아진다.
- 한계: 점수 기준표는 서비스 모델이 학습에 쓴 점포를 예측한 분포라 약간 좁다. 영업연수를 바꾸면 점수가 단조롭지 않게 움직인다(예: 0년 85, 3년 82, 10년 88). 점포 검색(상가업소번호 선택)과 주소→좌표 변환은 아직 없다.

## 실행
1. python build_service_ref.py   (backend/, 처음 한 번)
2. uvicorn main:app --port 8000  (backend/, 시작에 30초)
3. npm run dev                   (frontend/, /api -> 8000 프록시)
필요 패키지: fastapi, uvicorn, python-dotenv, xgboost, pandas, scikit-learn (+ 키가 있으면 google-genai)

## 알려진 한계
- 점수는 같은 업종의 부산 동 사이 백분위(높을수록 안전). 브랜드를 고르면 같은 브랜드끼리 비교(48개 동 표본, 첫 요청 7초).
- survivalProb 는 보정되지 않은 확률이라 화면에 쓰지 않는다. diffFromAvg 는 점수 - 50 (백분위라 평균이 50).
- 이유 목록에서 업종경기·구·행정동명·면적은 뺐다. 추세 피처(동 가게 수 감소가 생존 쪽으로 나오는 등)는 모델이 배운 방향 그대로라 해석에 주의.
- 서버가 데이터팀 저장소 경로에 의존한다. 배포하려면 필요한 파일만 model/ 로 옮겨야 한다.
