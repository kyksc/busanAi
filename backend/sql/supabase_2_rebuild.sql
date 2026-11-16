-- 2단계: 데이터 표 6개를 지우고 부산+서울(city 열) 표로 다시 만든다
-- 1단계(supabase_1_check.sql) 결과 B 가 비어 있을 때만 실행한다.
-- analysis_history, profiles 는 건드리지 않는다.
-- 표 정의는 feature/seoul-expansion 41642c3 docs/data/supabase_schema.sql 과 같다.
-- 단 dong_prediction_scores 는 점수표 모양(franchise·sites)으로 바꾼 정의 (supabase_5_scores_table.sql 과 같음).
-- 이 파일을 다시 실행하면 점수도 지워지므로 backend/scripts/build_score_sql.py 로 다시 넣는다.
-- 전체가 한 트랜잭션: 중간에 하나라도 실패하면 아무것도 지워지지 않는다 (CASCADE 를 쓰지 않음).

begin;

drop table if exists stores;
drop table if exists dong_population;
drop table if exists subway_stations;
drop table if exists station_traffic;
drop table if exists closure_stats;
drop table if exists dong_prediction_scores;

create table stores (
  city            text    not null,
  snapshot        text    not null,
  store_id        text    not null,
  name            text,
  branch          text,
  industry_major  text,
  industry_mid    text,
  industry_minor  text,
  gu              text,
  dong            text,
  legal_dong      text,
  road_address    text,
  floor           text,
  lon             double precision,
  lat             double precision,
  is_target       boolean not null,
  primary key (city, snapshot, store_id)
);
create index stores_dong_idx   on stores (city, dong, industry_minor);
create index stores_legal_idx  on stores (city, legal_dong, industry_minor);
create index stores_gu_idx     on stores (city, gu, industry_minor);

create table dong_population (
  city                   text not null,
  year                   int  not null,
  gu                     text not null,
  dong                   text not null,
  population             int,
  age20_ratio            double precision,
  age3040_ratio          double precision,
  households             int,
  single_household_ratio double precision,
  primary key (city, year, gu, dong)
);

create table subway_stations (
  city     text not null,
  name     text not null,
  line     text,
  operator text,
  lat      double precision,
  lon      double precision
);

create table station_traffic (
  city    text not null,
  year    int  not null,
  station text not null,
  riders  bigint,
  primary key (city, year, station)
);

create table closure_stats (
  city             text not null,
  obs_year         int  not null,
  industry         text not null,
  gu               text not null,
  dong             text not null,
  stores           int  not null,
  closed_within_1y int  not null,
  primary key (city, obs_year, industry, gu, dong)
);

create table dong_prediction_scores (
  city       text    not null,
  gu         text    not null,
  dong       text    not null,
  industry   text    not null,
  franchise  boolean not null,
  score      double precision not null,
  sites      int     not null,
  model_ver  text    not null,
  created_at timestamptz default now(),
  primary key (city, gu, dong, industry, franchise)
);
create index dong_prediction_scores_rank_idx on dong_prediction_scores (city, industry, franchise, score desc);

-- 읽기 전용 (RLS + select 정책만)
alter table stores                 enable row level security;
alter table dong_population        enable row level security;
alter table subway_stations        enable row level security;
alter table station_traffic        enable row level security;
alter table closure_stats          enable row level security;
alter table dong_prediction_scores enable row level security;

create policy "read only" on stores                 for select using (true);
create policy "read only" on dong_population        for select using (true);
create policy "read only" on subway_stations        for select using (true);
create policy "read only" on station_traffic        for select using (true);
create policy "read only" on closure_stats          for select using (true);
create policy "read only" on dong_prediction_scores for select using (true);

commit;

-- 확인: 6개 표 모두 city 열이 맨 앞에 있고, analysis_history·profiles 는 그대로
select table_name, column_name
from information_schema.columns
where table_schema = 'public' and ordinal_position = 1
order by table_name;
