-- 3단계: CSV 를 다 넣은 뒤 행 수 확인 (읽기만 한다)
-- 기대값 (zip README 기준, 부산 / 서울)
--   stores           153,680 / 530,551
--   dong_population    1,025 /   2,132
--   subway_stations      151 /     460
--   station_traffic      540 /   1,226
--   closure_stats     33,183 /  72,940
select 'stores' as table_name, city, count(*) from stores group by city
union all select 'dong_population', city, count(*) from dong_population group by city
union all select 'subway_stations', city, count(*) from subway_stations group by city
union all select 'station_traffic', city, count(*) from station_traffic group by city
union all select 'closure_stats',   city, count(*) from closure_stats group by city
order by 1, 2;
