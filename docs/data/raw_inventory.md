# data/raw 목록

2026-10-29 기준. `data/raw/`는 git에서 제외되므로(`.gitignore`의 `data/raw/*`) 무엇이 있는지 여기에 적는다. 전체 17GB이고, 그중 12.4GB는 코드에서 읽지 않는 전국 상가정보 원본이다.

"읽는 스크립트"는 `scripts/`에서 파일 이름으로 검색한 결과다. `fetch_*`만 있는 것은 받기만 하고 모델에는 쓰지 않는다.

## 1. 모델 파이프라인에서 읽는 것

| 파일 | 크기 | 기간 | 원천 | 읽는 스크립트 |
|---|---|---|---|---|
| `상가(상권)정보_부산_{YYYYMM}.csv` 27개 | 2.1G | 2019-12 ~ 2026-06 분기 (2025-09분은 `202510`) | 소상공인시장진흥공단 상가정보에서 부산만 뽑음 | build_labels, franchise_features, spatial_features, trend_features |
| `license/` 195개 | 208M | 인허가일 ~ 현재 | LOCALDATA 부산 인허가 (cp949) | license_features, license_catalog, license_close_labels, place_history, store_extra_features |
| `busan_commercial_history.csv` | 58M | 개업·폐업 ~ 2023-06 | 부산시 상권 점포이력 API | place_history |
| `ftc_brands_`, `ftc_brand_stats_`, `ftc_brand_startup_`, `ftc_brand_area_`, `ftc_hq_` (각 2018~2025) | 약 25M | 2018 ~ 2025 | 공정위 가맹사업 정보 | brand_features, store_extra_features, brand_compare |
| `101_DT_1KC2020_*.csv` | 348K | 연도별 | KOSIS 서비스업생산지수 | industry_index_features |
| `AL_D151_26_20260526.csv` | 76M | 2026 한 해 | 개별공시지가 | landprice_features |
| `_census_reqdoc_*`, `_grid_border_*` 4개 | 421M | 2025 | SGIS 500m 격자 통계·경계 | grid_features |
| `KOSIS_인구5세별_행정동_202012_202112.csv`, `주민등록_성별연령별인구_행정동_*`, `주민등록_세대원수별세대수_행정동_*` | 9M | 2020 ~ 2024 연말 | KOSIS, 주민등록 | population_features |
| `도시철도역사정보_표준데이터.csv`, `부산교통공사_역별수송실적_*` 5개 | 0.2M | 2020 ~ 2024 | 부산교통공사 | access_features |
| `부산광역시_시간대_행정동별 인구이동건수_20220630.csv` | 0.5M | 2022-04 ~ 06 | 부산시 | mobility_features |
| `일별 행정동 시간 생활인구 / 시간 소비매출 / 업종(대) 소비매출 월별 일평균.xlsx` | 17M | 2023 | 부산시 | hourly_features, mobility_features |
| `임대동향 지역별 임대료(...)_{소규모,중대형,집합} 상가.csv` 12개 | 0.2M | 2020Q1 ~ 2026Q2 | 한국부동산원 | rent_features |
| `sangga_api/상가정보_API_부산_20261015.csv` | 73M | 2026-10-15 | 상가정보 API 스냅샷 | snapshot_sangga_api가 씀. 분기마다 한 파일씩 쌓는 용도 |

## 2. 받았지만 모델에 안 쓰는 것

| 파일 | 크기 | 이유 |
|---|---|---|
| `busan_dong_sales_biz.csv` | 5.9M | 2023-01부터만 있어 학습 기간에 못 씀 (HISTORY 8.3) |
| `ftc_area_avg_sales_*` 3개 | 0.3M | 넣으면 −0.009, 유의하게 하락 (HISTORY 8.3) |
| `ftc_burden_2024`, `ftc_burden_2025` | 0.8M | 창업비용과 상관 0.95 (HISTORY 8.3) |
| `ftc_indutydist_*` 2개 | 8K | 전국 집계표라 점포 피처가 못 됨 |
| `국민연금공단_국민연금 가입 사업장 내역_*` 7개 | 720M | 읽는 스크립트 없음. 법인 단위라 점포에 못 붙인다 (HISTORY 9) |
| `nowcast_busan.csv`, `국가데이터처_나우캐스트 포털 지표 데이터_20260426/` | 183M | 읽는 스크립트 없음. 주간 전국 증감률이라 못 씀 (HISTORY 9) |
| `가맹점_카드매출액_2020년_1월.csv`, `가맹점_카드매출액_52주전 (1).csv` | 20K | 읽는 스크립트 없음, 출처 미상 |
| `datago/` 18개 | 32M | 공공데이터포털 후보 확인용 (`datago_busan_candidates.md`). 학원·지하도상가·대규모점포는 현재 한 장뿐이고, 시간대별 승하차는 2026-01 ~ 09만 있다 |

## 3. 전국 상가정보 원본 (코드에서 안 읽음)

| 파일 | 크기 | 내용 |
|---|---|---|
| `소상공인시장진흥공단_상가(상권)정보_{YYYYMMDD}.zip` 20개 | 5.7G | 분기별 전국 파일 (zip 안에 zip 한 겹 더) |
| `소상공인시장진흥공단_상가(상권)정보_{YYYY}1231/` 7개 | 6.4G | 연말 전국 파일. 2020~2022는 zip 1개, 2023~2026은 시도별 CSV 17~18개를 풀어 둠 |
| `상가(상권)정보_20191231/2019년4분기/` | 0.3G | 2019-12 전국 zip (파일 이름은 `대구_201912.zip`) |

부산 CSV(1절 첫 줄)는 모두 여기서 뽑았다. 다른 도시 실험(`seoul_experiment.py`, `CITY=서울`)을 다시 할 때만 필요하다. 그때도 `build_labels.py`는 `상가(상권)정보_서울_{YYYYMM}.csv`를 읽으므로 먼저 이 원본에서 서울 파일을 뽑아야 한다.

## 정리 후보 (아직 지우지 않음)

| 대상 | 아낄 용량 | 판단 |
|---|---|---|
| 3절 전국 상가정보 원본 | 12.4G | 부산 CSV가 다 있으므로 지워도 파이프라인은 돈다. 다른 도시를 다시 할 계획이 없으면 외장 드라이브나 팀 드라이브로 옮긴다 |
| 국민연금 7개 | 0.7G | 쓰지 않기로 결론 남 |
| 나우캐스트 2개 | 0.2G | 쓰지 않기로 결론 남 |
| `가맹점_카드매출액_*` 2개 | 거의 없음 | 출처 미상, 안 씀 |
