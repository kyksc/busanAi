import { redirect, type LoaderFunctionArgs } from 'react-router'
import { setHistoryOwner } from '../lib/history'
import { supabase } from '../lib/supabase'
import { safeNext } from './auth'

// 페이지를 그리기 전에(라우터 loader에서) 로그인 여부를 확인한다.
// 컴포넌트 안에서 <Navigate>로 보내면, 페이지 전환 애니메이션이 사라지는 페이지를 붙잡아 두는 동안
// 이동이 반복돼 무한 렌더링이 생긴다.
async function hasSession() {
  if (!supabase) return false
  const { data } = await supabase.auth.getSession()
  // 첫 화면에서 이력 페이지가 로그인 이벤트보다 먼저 그려질 수 있어 여기서도 이력 주인을 정해 둔다
  setHistoryOwner(data.session?.user.id ?? null)
  return data.session !== null
}

// 로그인해야 들어갈 수 있는 페이지: 로그인 전이면 로그인 화면으로 보내고, 끝나면 원래 주소로 돌아온다
export async function requireAuth({ request }: LoaderFunctionArgs) {
  if (await hasSession()) return null
  const url = new URL(request.url)
  throw redirect(`/login?next=${encodeURIComponent(url.pathname + url.search)}`)
}

// 로그인 화면: 이미 로그인했으면 가려던 곳으로 보낸다
export async function redirectIfAuthed({ request }: LoaderFunctionArgs) {
  if (!(await hasSession())) return null
  throw redirect(safeNext(new URL(request.url).searchParams.get('next')))
}
