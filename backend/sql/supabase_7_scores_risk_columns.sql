-- dong_prediction_scores 에 새 점수 공식(T_bc3h_all, 2026-11-26) 열을 더한다. 있는 행·기본키·RLS 는 그대로
-- 실행 후 scripts/build_score_sql.py 로 새 점수표(model/t_bc3h_all)를 다시 넣는다 (도시마다 첫 파일이 그 도시 행을 지우고 넣음)
-- score 는 예전 화면 호환용 순위(0~100)로 남긴다. 답변·Text-to-SQL 에서는 ratio·grade 를 쓴다

alter table dong_prediction_scores
  add column if not exists closure_risk   double precision,  -- 1년 안 폐업 위험 0~1 (자리가 적으면 업종 평균 쪽으로 당긴 값)
  add column if not exists industry_avg   double precision,  -- 같은 도시·업종 평균 폐업 위험
  add column if not exists ratio          double precision,  -- closure_risk ÷ industry_avg (1보다 작으면 평균보다 덜 위험)
  add column if not exists grade          text,              -- 매우 낮음 / 낮음 / 보통 / 높음 / 매우 높음 (경계 0.8 / 0.95 / 1.05 / 1.2)
  add column if not exists reference      boolean,           -- 자리 20곳 미만 → 참고용
  add column if not exists live_pop       int,               -- 생활인구 일평균 (2024, 점수에는 안 섞음)
  add column if not exists live_pop_level text;              -- 많음 / 보통 / 적음

-- 확인: 새 열 7개가 보이면 된다
select column_name, data_type from information_schema.columns
where table_schema = 'public' and table_name = 'dong_prediction_scores'
order by ordinal_position;
