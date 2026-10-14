-- Supabase(PostgreSQL) 스키마: Text-to-SQL(F4)용 읽기 전용 데이터. PRD 5장 F4, 6장, 10장.
-- 데이터 생성: scripts/export_supabase.py -> data/interim/supabase/*.csv (git 미추적)
-- 적재: Supabase 대시보드 Table Editor의 "Import data from CSV" 또는 psql \copy.
--       테이블을 먼저 이 파일로 만든 뒤 CSV를 import한다 (컬럼 이름이 CSV 헤더와 같다).
-- 용량: stores 약 27만 행 (무료 플랜 500MB 안에서 인덱스 포함 약 100MB 예상).

create table if not exists stores (
  snapshot        text    not null,      -- 기준 연말 스냅샷 'YYYYMM' (201912~202512). 전 업종은 202512만
  store_id        text    not null,      -- 상가업소번호
  name            text,                  -- 상호명
  branch          text,                  -- 지점명
  industry_major  text,                  -- 상권업종대분류명 (음식, 소매, 서비스 ...)
  industry_mid    text,
  industry_minor  text,                  -- 상권업종소분류명. 대상 4업종: 카페, 편의점, 미용실, 치킨
  gu              text,                  -- 시군구명 (부산 16개 구·군)
  dong            text,                  -- 행정동명 (예: 전포1동)
  legal_dong      text,                  -- 법정동명 (예: 전포동). 사용자가 말하는 동 이름은 대개 법정동
  road_address    text,
  floor           text,
  lon             double precision,
  lat             double precision,
  is_target       boolean not null,      -- 4업종 여부
  primary key (snapshot, store_id)
);
create index if not exists stores_dong_idx   on stores (snapshot, dong, industry_minor);
create index if not exists stores_legal_idx  on stores (snapshot, legal_dong, industry_minor);
create index if not exists stores_gu_idx     on stores (snapshot, gu, industry_minor);

create table if not exists dong_population (
  year                   int  not null,   -- 12월 말 기준 (2020~2024)
  gu                     text not null,
  dong                   text not null,   -- 행정동명
  population             int,
  age20_ratio            double precision,
  age3040_ratio          double precision,
  households             int,             -- 2020·2021은 NULL (동 단위 세대 통계 없음)
  single_household_ratio double precision, -- 2020·2021은 NULL
  primary key (year, gu, dong)
);

create table if not exists subway_stations (
  name     text not null,                -- 역명 (정규화: '역' 접미 제거)
  line     text,
  operator text,
  lat      double precision,
  lon      double precision
);

create table if not exists station_traffic (
  year    int  not null,
  station text not null,                 -- 부산교통공사 1~4호선만 (환승역은 호선 합산)
  riders  bigint,                        -- 연간 승차+하차
  primary key (year, station)
);

-- 학습 라벨 기준 집계: 관측 연도(12월)의 점포 수와 1년 안에 사라진(폐업) 점포 수
create table if not exists closure_stats (
  obs_year         int  not null,
  industry         text not null,
  gu               text not null,
  dong             text not null,
  stores           int  not null,
  closed_within_1y int  not null,
  primary key (obs_year, industry, gu, dong)
);

-- 모델 예측 결과 (백엔드/모델 담당이 채운다): 동 x 업종 점수
create table if not exists dong_prediction_scores (
  gu         text not null,
  dong       text not null,
  industry   text not null,
  score      double precision,           -- 0~100
  survival_prob double precision,
  grid_count int,                        -- 계산에 쓴 100m 격자 수
  model_ver  text,
  created_at timestamptz default now(),
  primary key (gu, dong, industry)
);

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
--   where snapshot = '202512' and industry_minor = '카페' and (legal_dong = '전포동' or dong like '전포%');
-- "해운대구 편의점은 2020년 대비 얼마나 늘었어?"
--   select snapshot, count(*) from stores
--   where gu = '해운대구' and industry_minor = '편의점' and snapshot in ('202012','202512') group by snapshot;
-- "부산에서 카페 폐업률이 가장 높은 동 5곳은?" (표본이 너무 작은 동 제외)
--   select gu, dong, sum(closed_within_1y)::float / sum(stores) as rate, sum(stores) as n
--   from closure_stats where industry = '카페' and obs_year = 2023
--   group by gu, dong having sum(stores) >= 30 order by rate desc limit 5;
-- "서면역에서 제일 가까운 치킨집 3곳"
--   (환승역은 호선마다 한 줄이라 한 줄만 고른다: 서면역은 1·2호선 두 줄)
--   select s.name, s.road_address from stores s,
--     (select lat, lon from subway_stations where name = '서면' limit 1) t
--   where s.snapshot = '202512' and s.industry_minor = '치킨'
--   order by (s.lat - t.lat)^2 + (s.lon - t.lon)^2 limit 3;
