-- 로그인 사용자별 분석 이력 (프론트 요청, feature/frontend-ui 6af4ef9)
-- 프론트가 supabase-js 로 직접 읽고 쓴다. 백엔드는 이 표를 쓰지 않는다.
-- 적용: Supabase 대시보드 → SQL Editor 에 전체를 붙여 넣고 Run. 여러 번 실행해도 결과가 같다.

-- 0) 예전 구조(dong, category, score, survival_prob 열)의 표가 있으면 비어 있을 때만 지우고 새로 만든다.
--    데이터가 들어 있으면 아무것도 지우지 않고 멈춘다 (백업 후 따로 옮길 것)
do $$
begin
  if to_regclass('public.analysis_history') is not null
     and not exists (select 1 from information_schema.columns
                     where table_schema = 'public' and table_name = 'analysis_history' and column_name = 'prediction') then
    if exists (select 1 from public.analysis_history limit 1) then
      raise exception '예전 구조의 analysis_history 에 데이터가 있어 중단합니다. 먼저 백업하세요.';
    end if;
    drop table public.analysis_history;
  end if;
end $$;

-- 1) 표: 프론트 HistoryItem 과 같은 모양 (question + prediction 통째로)
create table if not exists analysis_history (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null default auth.uid() references auth.users on delete cascade,
  question    text not null,
  prediction  jsonb not null,               -- PredictResponse 그대로 (frontend/src/types/api.ts)
  created_at  timestamptz not null default now()
);

-- 이력 화면은 "내 이력 최신순" 으로만 조회한다
create index if not exists analysis_history_user_idx on analysis_history (user_id, created_at desc);

-- 2) 본인 이력만 조회·추가·삭제 (수정은 하지 않음)
alter table analysis_history enable row level security;
drop policy if exists "own select" on analysis_history;
drop policy if exists "own insert" on analysis_history;
drop policy if exists "own delete" on analysis_history;
create policy "own select" on analysis_history for select using (user_id = auth.uid());
create policy "own insert" on analysis_history for insert with check (user_id = auth.uid());
create policy "own delete" on analysis_history for delete using (user_id = auth.uid());
