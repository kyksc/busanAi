https://drive.google.com/drive/folders/1WKBoUUBTzcQVgpOzmchK3LExZDZcQ232

# 부산 상권분석 AI

부산에서 창업하려는 자영업자가 자연어로 입지를 물으면,
**입지별 생존 확률을 예측하고 그 근거를 설명하는** 대화형 상권분석 서비스.

> 판단은 XGBoost, 말하기는 Gemini.

상세 기획은 `prd.md` 참고. (과목: 인공지능 / 팀 4명 / 10주)

---

## 디렉터리 구조 (PRD 7.5)

```
data/raw/         원본 공공데이터. 수정 금지. (git 추적 안 함)
data/interim/     부산 필터링·인코딩 정리 중간본. (git 추적 안 함)
data/processed/   최종 학습셋. (git 추적 안 함 — 아래 예외 1건)
model/            xgb_survival.pkl (추적 안 함), features.json (추적함)
backend/          FastAPI
frontend/         React + Vite
notebooks/        실험용. 머지 충돌 방지를 위해 1인 1파일
scripts/          데이터 파이프라인 스크립트
```

### 데이터 취급 규칙

- **대용량 파일은 git에 넣지 않는다.** 팀 공유는 외부 스토리지로.
  재현성은 데이터가 아니라 `scripts/`로 보장한다.
- `data/processed/sangga_labeled_202212_202312.csv`는 예전에 예외로 추적했지만, 라벨 보정이 계속
  바뀌어 고정 산출물이 아니게 되어 2026-09-29부터 추적하지 않는다. `build_labels.py`로 다시 만든다.
- `.env`는 절대 커밋하지 않는다. `.env.example`만 올린다.
- `notebooks/*.ipynb`는 JSON이라 머지 충돌 복구가 어렵다.
  파일명에 담당자를 넣어 1인 1파일로 쓴다. (예: `03_model_홍길동.ipynb`)

### 데이터 파이프라인

`data/raw/`에 필요한 원본(각 스크립트 docstring에 파일명 명시):
상가(상권)정보 부산 2019-12 ~ 2025-12(data.go.kr), 주민등록 성별연령별 인구·세대원수별 세대수
2022~2024년 12월(data.go.kr, CP949), 도시철도역사정보 표준데이터, 부산교통공사 역별 수송실적
2020~2024(data.go.kr), 행정안전부 인허가 부산 전체 195종 → `data/raw/license/{분야}_{업종}.csv`
(CP949, https://file.localdata.go.kr 에서 부산광역시 전체 다운로드. 목록·용도는 `docs/data/license_catalog.md`).

학습셋은 `train_2020`(2020-12→2021-12), `train_2021`(2021-12→2022-12), `train`(2022-12→2023-12),
`val`(2023-12→2024-12), `test`(2024-12→2025-12) 5개 스플릿이다. 2020-12/2021-12는 코로나 기간이라
폐업률이 대체로 낮은 편이니(4업종 미용실 5%/카페 11~12% vs 다른 시점 5~18%) 학습에 섞을지는 모델
담당과 상의할 것.

**라벨 3차 보정 (발행 공백, 2026-09-29 추가):** 202212→202312 쌍에서 "폐업" 27,980건 중 4,867건
(17.4%)이 상호·행정동·업종이 완전히 같은 채로 상가업소번호 그대로 202412에 재등장했다. 202312
원본이 다른 분기보다 5% 적어(152,326건 vs 앞뒤 160,678/161,440건) 그 분기 발행분 자체가 일부
빠졌던 것으로 보인다. `build_labels.py`가 비교시점+1 분기에 같은 번호가 그대로 다시 나오면 생존으로
되돌리도록 보정했다(`라벨보정="발행공백"`). 이 보정으로 `train` 폐업이 3,330건 → 2,962건으로
줄었다. 다른 쌍은 같은 방식으로 봐도 0~0.6%만 재등장해 202312만의 문제였다.

**라벨 4차 보정 (중복 등록, 2026-09-29 추가):** 한 가게가 같은 스냅샷에 번호 여러 개로 동시에
올라 있는 경우가 있다 (`지에스25화명`/`GS25화명`, `지에스25중동`/`지에스25중동(상품권)`). 한쪽 등록만
정리되면 가짜 폐업이 되고, 새 표기로 또 등록되면 가짜 신규가 된다. 반경 10m·같은 소분류·핵심 상호
("상품권"·끝의 "점" 제거 후 정규화 상호) 일치이면 같은 가게로 묶고(층이 다르면 제외), 대표 1건만
남긴다. 스냅샷마다 부산 전체 723~1,091건을 제거했고, 4업종 폐업은 스플릿마다 27~91건 줄었다
(편의점 폐업률 val 15.9% → 13.9%). 반경·추세 점포 수 피처도 같은 규칙으로 한 가게를 한 번만 센다.
소분류가 달라도 같은 중분류면 묶는다 (`지에스25반여점` 원래 번호는 슈퍼마켓, 새 번호는 편의점). 대표는 4업종
번호를 우선한다. **남은 한계**: 상호가 깨진 경우(`GS25N욕`)나 이름이 바뀐 점포는 이어지지 않는다
(2023 신규 GS 표기 편의점 26곳 중 폐업 19곳, 그중 약 10곳이 이 유형. 브랜드만으로 이으면 인근 다른 지점을
잘못 살릴 위험이 있어 하지 않았다).

**2020-12·2021-12 인구는 data.go.kr 이력이 2022-02부터만 있어 KOSIS(DT_1B04005N, 행정구역(읍면동)별
5세별 주민등록인구)로 대체했다** (`data/raw/KOSIS_인구5세별_행정동_202012_202112.csv`, CP949).
**세대원수별 세대수는 이 두 시점엔 동 단위 통계 자체가 없다** — jumin.mois.go.kr도 "법정동별 통계는
2022년 10월부터 조회 가능"이라 명시하고 있고, KOSIS 인구총조사는 5년 주기(2020/2025)라 2021년이 없다.
그래서 `train_2020`/`train_2021`은 **1인가구비율·세대당인구가 결측(NaN)**이다(동총인구·20대비율·
30-40대비율은 정상). `build_dataset.py`가 결측을 채우지 않고 그대로 두므로 XGBoost 쪽에서 인지하고
쓰면 된다.

```
pip install -r requirements.txt
cd scripts
python build_labels.py         # 생존/폐업 라벨 (5개 스플릿, 5차 보정: ID재등록·발행공백·중복등록·지연재등록)
python filter_industries.py    # 4업종 필터
python spatial_features.py     # 반경 300m 경쟁 피처
python franchise_features.py   # 프랜차이즈 여부 + 수작업 검수 샘플
python trend_features.py       # 동/업종 점포 증감률 (T-1 -> T)
python population_features.py  # 인구 피처 5종
python access_features.py      # 최근접역거리·역이용객수·대로변여부
python extra_features.py       # 추가 피처 후보 (앵커점포·병의원·학원·1층여부, PRD 7.3.2 ①)
python history_features.py     # 과거 폐업 이력 후보 (같은 주소·반경의 T-1 -> T 폐업 수/비율)
python license_features.py     # 인허가 매칭·영업연수·시설면적 (편의점은 담배소매업으로 매칭)
python landprice_features.py   # 개별공시지가 (효과 없음, 기록용. data/raw/AL_D151_26_*.csv 필요)
python mobility_features.py    # 시간대(오전·오후·심야) 유동 + 대략적 매출 조합 (openpyxl 필요)
python hourly_features.py      # 시간대별 소비매출 + 생활인구(주거·직장·방문) (openpyxl 필요)
python rent_features.py        # 상권 임대료 (한국부동산원 임대동향, 소규모 상가)
python industry_index_features.py  # 업종 경기 (통계청 서비스업생산지수 DT_1KC2020, data/raw/101_DT_1KC2020_*.csv)
python fetch_ftc_brand_stats.py    # 공정위 브랜드별 가맹점 현황 2019~2024 (.env FTC_BRAND_LIST_KEY)
python fetch_ftc_brand_startup.py  # 공정위 브랜드별 창업 금액 2019~2024 (같은 키)
python fetch_ftc_brand_area.py     # 공정위 브랜드 지역별 점포 수 2019~2024 (같은 키, 연도당 약 190회 호출, 약 10분)
python fetch_ftc_hq.py             # 공정위 가맹본부 일반 정보 2019~2024 (같은 키, 효과 없음, 기록용)
python brand_features.py           # 점포의 브랜드 통계 (가맹점수·폐점률·평균매출 등, 전년도 기준)
python grid_features.py            # 500m 격자 통계(인구·종사자·사업체, 연도별). 효과 없어 어느 버전에도 안 넣음. data/raw/_census_*, _grid_border_* 필요
python store_extra_features.py   # 브랜드 추세·인허가 세부 피처 (효과 없어 어느 버전에도 안 넣음)
python license_close_labels.py   # 폐업신고일 기준 1·2·3년 라벨(인허가 연결 점포) -> data/processed/license_close_labels.parquet
python snapshot_sangga_api.py     # (분기마다) 상가정보 API로 부산 현재 스냅샷 보관 -> data/raw/sangga_api/ (.env FTC_BRAND_LIST_KEY)
python make_versions.py        # 피처 구성 8개 버전 parquet -> data/processed/versions/{A_base,B_prev_all,E_all,F_compact,I_brand,J_best,K_robust,N_allfeat}/ (G, H, L_30feat, M_ensemble은 2026-10-10 정리, G·H 정의만 make_versions.py ARCHIVED_VERSIONS에 보관)
python compare_versions.py [--all-years]   # 버전별 모델 학습(xgboost 필요). --all-years는 2020~2024 관측 전체로 학습한 서비스용
python demo_questions.py [--all-years]     # 발표 데모 질문 6개를 버전별로 답 -> docs/data/demo_questions*.md
python model_cards.py          # 버전별 피처·주의사항·성능 정리(xgboost 필요) -> docs/data/models/{버전}.md, README.md
python license_history_features.py  # 인허가 기반 자리 장기 이력·주변 동종 흐름 (효과 없음, 기록용)
python license_catalog.py      # (선택) data/raw/license 전체 카탈로그 -> docs/data/license_catalog.md
python export_supabase.py      # Supabase 적재용 CSV (부산·서울) -> data/interim/supabase_busan_seoul/ (스키마: docs/data/supabase_schema.sql)
python serving_features.py --validate   # 서비스용 피처 계산이 학습 parquet과 일치하는지, 저장된 모델 예측까지 검증 (가이드: docs/data/serving_guide.md)
python serving_features.py 전포동 카페   # 동 이름 -> 격자별 피처 (백엔드 /predict 입력용, 모듈로 import해서 사용)
python new_openings.py         # 신규개업 여부 + docs/data/population_report.md
python build_dataset.py        # data/processed/{train_2020,train_2021,train,val,test}.parquet

python fetch_ftc_brands.py     # (선택) 공정위 브랜드 목록. .env에 FTC_BRAND_LIST_KEY 필요
```

피처 구성: `docs/data/feature_groups.json` (`build_dataset.py`가 생성). 채택 기준은 "성능을 크게 깎지 않으면 전부
포함"이다 (전부 포함 시 val AUC -0.005 ~ -0.012). 모델 담당은 이 파일의 `use_all_groups`·`categorical`·
`percentile_by_year`·`train_filter`를 읽어 쓴다.

데이터 점검 문서: `docs/data/population_report.md`(전체 vs 신규 개업 모집단),
`docs/data/HISTORY.md`(실험·검증·누수 점검 이력 통합본), `docs/data/franchise_review.md`(프랜차이즈 채점 결과),
`docs/data/license_catalog.md`(인허가 파일 목록).

---

## 브랜치 전략

```
master   ── 안정본. 마일스톤(4주차/7주차/9주차)에만 머지
develop  ── 통합·오류 검사 자리. 주 1회 통합
  └─ data/*, model/*, api/*, web/*   ── 역할별 작업 브랜치
```

| 브랜치 접두사 | 역할 | 소유 디렉터리 |
|---|---|---|
| `data/` | A. 데이터·라벨 | `data/`, `scripts/` |
| `model/` | B. 모델 | `model/`, `notebooks/` |
| `api/` | C. 백엔드·LLM | `backend/` |
| `web/` | D. 프론트 | `frontend/` |

- 작업 브랜치는 **`develop`에서** 딴다. `master`에서 따지 않는다.
- 머지 방향은 `작업 → develop → master`. 역류·건너뛰기 금지.
- `master` 직접 push 금지. PR + 리뷰 1명.
- 남의 디렉터리를 고쳐야 하면 PR을 따로 내고 소유자를 리뷰어로 지정한다.

### 참고 브랜치

- `original_resault` — 초기 Next.js 프로토타입(Kakao 지도, 상가/SGIS API 연동).
  스택이 달라 본 프로젝트에서는 쓰지 않지만, 화면 구성과 공공 API 연동 방식은 참고할 만하다.
