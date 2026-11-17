-- dong_prediction_scores 를 모델 점수표(model/.../area_scores.json) 모양으로 다시 만든다. (2026-11-16 실행 완료)
-- supabase_2_rebuild.sql 로 처음부터 만들면 이미 이 정의라서 이 파일은 필요 없다.
-- 예전 정의 (city, gu, dong, industry) 는 프랜차이즈 여부별 점수 2개를 담을 수 없어서 franchise 를 기본키에 넣는다.
--   grid_count(100m 격자 수, 예전 설계) → sites(점수를 낸 같은 업종 자리 수), survival_prob 는 점수표에 없어 뺀다.
-- 표가 비어 있을 때만 다시 만든다 (데이터가 있으면 예외로 전체 취소).
-- 데이터는 backend/scripts/build_score_sql.py 가 만든 SQL 로 넣는다 (대시보드 CSV import 는 한글이 깨짐).

begin;

do $$ begin
  if exists (select 1 from dong_prediction_scores) then
    raise exception 'dong_prediction_scores 에 데이터가 있어 멈춤';
  end if;
end $$;

drop table dong_prediction_scores;

create table dong_prediction_scores (
  city       text    not null,   -- '부산' / '서울'
  gu         text    not null,   -- 도시 이름 없이 ('중구'). 구 이름이 두 도시에 같으니 city 와 같이 건다
  dong       text    not null,   -- 행정동
  industry   text    not null,   -- 38업종 (stores.industry_minor, closure_stats.industry 와 같은 이름)
  franchise  boolean not null,   -- 프랜차이즈 가게로 열 때의 점수면 true, 개인 가게면 false
  score      double precision not null,  -- 0~100. 같은 도시·업종·프랜차이즈 설정 안에서 동끼리 비교한 백분위 (높을수록 1년 안 폐업 위험이 낮은 편). 확률 아님
  sites      int     not null,   -- 점수를 낸 그 동의 같은 업종 자리 수 (5곳 미만인 동은 행이 없음)
  model_ver  text    not null,   -- 예: T_bc3h_seoul
  created_at timestamptz default now(),
  primary key (city, gu, dong, industry, franchise)
);
create index dong_prediction_scores_rank_idx on dong_prediction_scores (city, industry, franchise, score desc);

alter table dong_prediction_scores enable row level security;
create policy "read only" on dong_prediction_scores for select using (true);

commit;

-- 확인: 열 목록
select column_name, data_type, is_nullable
from information_schema.columns
where table_schema = 'public' and table_name = 'dong_prediction_scores'
order by ordinal_position;
