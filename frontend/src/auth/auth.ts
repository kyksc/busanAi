import type { AuthError, Session, User } from '@supabase/supabase-js'
import { createContext, useContext } from 'react'

export interface AuthState {
  configured: boolean // .env에 Supabase 값이 있는지
  loading: boolean // 저장된 세션을 확인하는 중
  session: Session | null
  user: User | null
}

export interface AuthActions {
  signIn: (email: string, password: string) => Promise<void>
  // 가입 확인 메일을 켜 두면 세션 없이 끝난다 → needsConfirm으로 안내
  signUp: (email: string, password: string) => Promise<{ needsConfirm: boolean }>
  signInWithGoogle: (next?: string) => Promise<void>
  sendPasswordReset: (email: string) => Promise<void>
  updatePassword: (password: string) => Promise<void>
  signOut: () => Promise<void>
}

export type AuthValue = AuthState & AuthActions

export const AuthContext = createContext<AuthValue | null>(null)

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth는 AuthProvider 안에서만 쓸 수 있습니다.')
  return ctx
}

// Supabase 오류를 화면에 보여 줄 한국어 문구로 바꾼다
export function authMessage(e: unknown): string {
  const err = e as Partial<AuthError> & { message?: string }
  switch (err.code) {
    case 'invalid_credentials':
      return '이메일 또는 비밀번호가 맞지 않습니다.'
    case 'user_already_exists':
    case 'email_exists':
      return '이미 가입된 이메일입니다. 로그인해 주세요.'
    case 'email_not_confirmed':
      return '가입 확인 메일의 링크를 먼저 눌러 주세요.'
    case 'weak_password':
      return '비밀번호가 너무 약합니다. 6자 이상으로 정해 주세요.'
    case 'over_email_send_rate_limit':
    case 'over_request_rate_limit':
      return '요청이 너무 잦습니다. 잠시 뒤 다시 시도해 주세요.'
    case 'validation_failed':
      return '이메일 형식을 확인해 주세요.'
    case 'same_password':
      return '이전과 다른 비밀번호를 입력해 주세요.'
  }
  if (err.message === 'Failed to fetch') return '로그인 서버에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요.'
  return err.message || '알 수 없는 오류가 발생했습니다.'
}

// 로그인 뒤 돌아갈 주소. 외부 주소로 튕기지 않도록 앱 안 경로만 허용한다
export function safeNext(next: string | null, fallback = '/chat') {
  return next && next.startsWith('/') && !next.startsWith('//') ? next : fallback
}
