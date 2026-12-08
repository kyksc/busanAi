-- Supabase(PostgreSQL) 스키마: Text-to-SQL(F4)용 읽기 전용 데이터. PRD 5장 F4, 6장, 10장.
-- 데이터 생성: scripts/export_supabase.py -> data/interim/supabase_busan_seoul/*.csv (git 미추적, UTF-8 BOM 없음)
-- 2026-11-15: 부산·서울 두 도시. 모든 표 맨 앞에 city ('부산' / '서울'). 구 이름(중구·강서구)이 두 도시에 같으니 구로 거를 때 city도 같이 건다.
--             예전(부산 4업종) 표가 이미 있으면 열이 달라 import가 실패한다. 예전 표를 지우고 이 파일로 다시 만든다.
-- 적재: Supabase 대시보드 Table Editor의 "Import data from CSV" 또는 psql \copy.
--       테이블을 먼저 이 파일로 만든 뒤 CSV를 import한다 (컬럼 이름이 CSV 헤더와 같다).
-- 용량: stores 약 68만 행, CSV 150MB (무료 플랜 500MB). 점포 연도별 이력은 넣지 않는다: 연도별 점포 수는 closure_stats로 본다.

create table if not exists stores (
  city            text    not null,      -- '부산' / '서울'
  snapshot        text    not null,      -- 기준 스냅샷 'YYYYMM'. 지금은 202512 하나 (전 업종)
  store_id        text    not null,      -- 상가업소번호
  name            text,                  -- 상호명
  branch          text,                  -- 지점명
  industry_major  text,                  -- 상권업종대분류명 (음식, 소매, 서비스 ...)
  industry_mid    text,
  industry_minor  text,                  -- 상권업종소분류명. 서비스 38업종 이름과 같다 (closure_stats.industry와 조인 가능)
  gu              text,                  -- 시군구명 (부산 16개 구·군, 서울 25개 구)
  dong            text,                  -- 행정동명 (예: 전포1동)
  legal_dong      text,                  -- 법정동명 (예: 전포동). 사용자가 말하는 동 이름은 대개 법정동
  road_address    text,
  floor           text,
  lon             double precision,
  lat             double precision,
  is_target       boolean not null,      -- 서비스 38업종 여부
  primary key (city, snapshot, store_id)
);
create index if not exists stores_dong_idx   on stores (city, dong, industry_minor);
create index if not exists stores_legal_idx  on stores (city, legal_dong, industry_minor);
create index if not exists stores_gu_idx     on stores (city, gu, industry_minor);

create table if not exists dong_population (
  city                   text not null,
  year                   int  not null,   -- 12월 말 기준 (2020~2024)
  gu                     text not null,
  dong                   text not null,   -- 행정동명
  population             int,
  age20_ratio            double precision,
  age3040_ratio          double precision,
  households             int,             -- 2020·2021은 NULL (동 단위 세대 통계 없음)
  single_household_ratio double precision, -- 2020·2021은 NULL
  primary key (city, year, gu, dong)
);

create table if not exists subway_stations (
  city     text not null,                -- 도시 좌표 범위로 나눔 (부산은 김해·양산, 서울은 경기·인천 역도 들어 있다)
  name     text not null,                -- 역명 (정규화: '역' 접미 제거). 환승역은 호선마다 한 줄
  line     text,
  operator text,
  lat      double precision,
  lon      double precision
);

create table if not exists station_traffic (
  city    text not null,
  year    int  not null,
  station text not null,                 -- 부산교통공사 1~4호선, 서울교통공사 1~8호선만 (환승역은 호선 합산)
  riders  bigint,                        -- 연간 승차+하차
  primary key (city, year, station)
);

-- 학습 라벨 기준 집계: 관측 연도(12월)의 점포 수와 1년 안에 사라진(폐업) 점포 수. 38업종, 관측 2020~2024
create table if not exists closure_stats (
  city             text not null,
  obs_year         int  not null,
  industry         text not null,         -- 38업종 (상권업종소분류명)
  gu               text not null,
  dong             text not null,
  stores           int  not null,
  closed_within_1y int  not null,
  primary key (city, obs_year, industry, gu, dong)
);

-- 모델 예측 결과 (백엔드/모델 담당이 채운다): 동 x 업종 x 프랜차이즈 점수. 2026-11-16 모델 점수표(area_scores.json) 모양으로 맞춤
create table if not exists dong_prediction_scores (
  city       text    not null,           -- '부산' / '서울'
  gu         text    not null,           -- 도시 이름 없이 ('중구'). 구 이름이 두 도시에 같으니 city 와 같이 건다. 모델 점수표의 '서울 중구'는 city='서울', gu='중구'로 나눠 넣는다
  dong       text    not null,           -- 행정동
  industry   text    not null,           -- 38업종 (stores.industry_minor, closure_stats.industry 와 같은 이름)
  franchise  boolean not null,           -- 프랜차이즈 가게로 열 때의 점수면 true, 개인 가게면 false
  score      double precision not null,  -- 0~100. 같은 도시·업종·프랜차이즈 설정 안에서 동끼리 비교한 백분위 (높을수록 1년 안 폐업 위험이 낮은 편). 확률 아님
  sites      int     not null,           -- 점수를 낸 그 동의 같은 업종 자리 수 (5곳 미만인 동은 행이 없음)
  model_ver  text    not null,           -- 예: T_bc3h_seoul
  created_at timestamptz default now(),
  primary key (city, gu, dong, industry, franchise)
);
create index if not exists dong_prediction_scores_rank_idx on dong_prediction_scores (city, industry, franchise, score desc);

-- ---- 읽기 전용 접근 (PRD 10장: 키워드 차단 + 읽기 전용 계정 + RLS 이중 강제) ----
alter table stores            enable row level security;
alter table dong_population   enable row level security;
alter table subway_stations          enable row level security;
alter table station_traffic enable row level security;
alter table closure_stats     enable row level security;
alter table dong_prediction_scores       enable row level security;

create policy "read only" on stores            for select using (true);
create policy "read only" on dong_population   for select using (true);
create policy "read only" on subway_stations          for select using (true);
create policy "read only" on station_traffic for select using (true);
create policy "read only" on closure_stats     for select using (true);
create policy "read only" on dong_prediction_scores       for select using (true);

-- Text-to-SQL 전용 계정. 이 계정에는 SELECT만 준다. 비밀번호는 Supabase 대시보드에서 따로 설정한다.
-- create role text2sql_reader login password '<대시보드에서 설정>';
-- grant usage on schema public to text2sql_reader;
-- grant select on stores, dong_population, subway_stations, station_traffic, closure_stats, dong_prediction_scores to text2sql_reader;
-- alter role text2sql_reader set statement_timeout = '5s';

-- ---- 예시 질문과 SQL (Text-to-SQL 프롬프트의 few-shot 후보) ----
-- "전포동에 카페 몇 개야?" (법정동 또는 행정동 이름 모두 받을 것)
--   select count(*) from stores
--   where city = '부산' and industry_minor = '카페' and (legal_dong = '전포동' or dong like '전포%');
-- "해운대구 편의점은 2020년 대비 얼마나 늘었어?" (연도별 점포 수는 closure_stats. 38업종만)
--   select obs_year, sum(stores) from closure_stats
--   where city = '부산' and gu = '해운대구' and industry = '편의점' and obs_year in (2020, 2024) group by obs_year;
-- "부산에서 카페 폐업률이 가장 높은 동 5곳은?" (표본이 너무 작은 동 제외)
--   select gu, dong, sum(closed_within_1y)::float / sum(stores) as rate, sum(stores) as n
--   from closure_stats where city = '부산' and industry = '카페' and obs_year = 2023
--   group by gu, dong having sum(stores) >= 30 order by rate desc limit 5;
-- "서울 중구랑 부산 중구 카페 수 비교" (구 이름이 같으니 city로 나눈다)
--   select city, count(*) from stores where gu = '중구' and industry_minor = '카페' group by city;
-- "서면역에서 제일 가까운 치킨집 3곳"
--   (환승역은 호선마다 한 줄이라 한 줄만 고른다: 서면역은 1·2호선 두 줄)
--   select s.name, s.road_address from stores s,
--     (select lat, lon from subway_stations where city = '부산' and name = '서면' limit 1) t
--   where s.city = '부산' and s.industry_minor = '치킨'
--   order by (s.lat - t.lat)^2 + (s.lon - t.lon)^2 limit 3;
