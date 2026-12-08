import { createClient } from '@supabase/supabase-js'

// 로그인(Supabase Auth)용 클라이언트. URL·공개 키가 .env에 없으면 null이고, 로그인 화면에 설정 안내를 띄운다.
const url = import.meta.env.VITE_SUPABASE_URL
const anonKey = import.meta.env.VITE_SUPABASE_ANON_KEY

export const supabase =
  url && anonKey
    ? createClient(url, anonKey, {
        auth: {
          // 구글 로그인·비밀번호 재설정 메일에서 돌아올 때 주소의 code를 세션으로 자동 교환한다
          flowType: 'pkce',
          detectSessionInUrl: true,
          persistSession: true,
          autoRefreshToken: true,
        },
      })
    : null
