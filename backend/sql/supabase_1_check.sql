-- 1단계: 확인만 한다 (아무것도 바꾸지 않음)
-- Supabase SQL Editor 에 붙여 넣고 Run. 결과 3개를 확인한다.

-- A) public 표 목록과 대략적인 행 수
--    지울 6개: stores, dong_population, subway_stations, station_traffic, closure_stats, dong_prediction_scores
--    남길 표: analysis_history, profiles (로그인·분석 기록)
select c.relname as table_name,
       c.reltuples::bigint as approx_rows,
       case when c.relname in ('stores', 'dong_population', 'subway_stations',
                               'station_traffic', 'closure_stats', 'dong_prediction_scores')
            then '지움' else '남김' end as plan
from pg_class c join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'public' and c.relkind = 'r'
order by plan, table_name;

-- B) 지울 6개 표에 기대는 다른 객체 (뷰·외래키). 결과가 비어 있어야 안전하다
select distinct dep.relname as depends_on, obj.relname as dependent_object, obj.relkind
from pg_depend d
join pg_rewrite r on r.oid = d.objid
join pg_class obj on obj.oid = r.ev_class
join pg_class dep on dep.oid = d.refobjid
where dep.relname in ('stores', 'dong_population', 'subway_stations',
                      'station_traffic', 'closure_stats', 'dong_prediction_scores')
  and obj.relname <> dep.relname
union all
select confrelid::regclass::text, conrelid::regclass::text, 'fk'
from pg_constraint
where contype = 'f'
  and confrelid::regclass::text in ('stores', 'dong_population', 'subway_stations',
                                    'station_traffic', 'closure_stats', 'dong_prediction_scores');

-- C) 남길 표의 행 수 (2단계 후에 같은 숫자인지 다시 본다)
select 'analysis_history' as table_name, count(*) from analysis_history
union all
select 'profiles', count(*) from profiles;
