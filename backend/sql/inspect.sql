-- 현재 Supabase 상태 점검 (읽기만 한다. 아무것도 바꾸지 않음)
-- SQL Editor 에서 블록 하나씩 실행하고 결과를 확인한다

-- 1) public 표별 RLS 켜짐 여부와 행 수 (approx_rows 는 추정치, -1 이면 아직 통계 없음)
select c.relname as table_name, c.relrowsecurity as rls_on, c.reltuples::bigint as approx_rows
from pg_class c join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'public' and c.relkind = 'r'
order by 1;

-- 2) RLS 정책 목록
select tablename, policyname, cmd, roles, qual, with_check
from pg_policies
where schemaname = 'public'
order by 1, 2;

-- 3) 로그인 관련 표와 점수 표의 열 구조
select table_name, column_name, data_type, is_nullable, column_default
from information_schema.columns
where table_schema = 'public' and table_name in ('analysis_history', 'profiles', 'dong_prediction_scores')
order by table_name, ordinal_position;

-- 4) 가입 시 profiles 자동 생성 트리거가 있는지 (auth.users 에 걸린 트리거)
select t.tgname, pg_get_triggerdef(t.oid) as definition
from pg_trigger t
join pg_class c on c.oid = t.tgrelid
join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'auth' and c.relname = 'users' and not t.tgisinternal;
