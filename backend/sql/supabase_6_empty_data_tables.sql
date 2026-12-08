-- 데이터 표 5개만 비운다 (상철님이 CSV 를 고쳐 다시 올렸을 때. 표 정의·권한·RLS 는 그대로)
-- 지우지 않는 표: dong_prediction_scores (모델 점수, scripts/build_score_sql.py 로 넣음), analysis_history, profiles
-- 비운 뒤 Table Editor 로 CSV 5개를 넣고 scripts/verify_supabase_csv.py 로 한 행씩 확인한다
-- (stores.csv 는 150MB 라 대시보드에서 실패하면 나눠서 넣는다)

begin;
truncate table stores, dong_population, subway_stations, station_traffic, closure_stats;
commit;

-- 확인: 5개 표 0행, 점수표는 그대로
select 'stores' as table_name, count(*) from stores
union all select 'dong_population', count(*) from dong_population
union all select 'subway_stations', count(*) from subway_stations
union all select 'station_traffic', count(*) from station_traffic
union all select 'closure_stats', count(*) from closure_stats
union all select 'dong_prediction_scores', count(*) from dong_prediction_scores;
