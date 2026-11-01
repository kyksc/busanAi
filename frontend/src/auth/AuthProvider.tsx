import { useEffect, useState, type ReactNode } from 'react'
import { clearChatSession } from '../lib/chatSession'
import { setHistoryOwner } from '../lib/history'
import { supabase } from '../lib/supabase'
import { AuthContext, type AuthActions, type AuthState } from './auth'

const origin = () => window.location.origin

function client() {
  if (!supabase) throw new Error('로그인 설정이 없습니다. frontend/.env에 Supabase 값을 넣어 주세요.')
  return supabase
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({
    configured: supabase !== null,
    loading: supabase !== null,
    session: null,
    user: null,
  })

  useEffect(() => {
    if (!supabase) return
    // 첫 이벤트(INITIAL_SESSION)에 저장된 세션 확인 결과가 온다
    const { data } = supabase.auth.onAuthStateChange((event, session) => {
      // 로그아웃하면 대화를 지운다. 키가 계정별이라 주인을 바꾸기 전에 불러야 한다
      if (event === 'SIGNED_OUT') clearChatSession()
      setHistoryOwner(session?.user.id ?? null)
      setState((s) => ({ ...s, loading: false, session, user: session?.user ?? null }))
    })
    return () => data.subscription.unsubscribe()
  }, [])

  const actions: AuthActions = {
    async signIn(email, password) {
      const { error } = await client().auth.signInWithPassword({ email, password })
      if (error) throw error
    },
    async signUp(email, password) {
      const { data, error } = await client().auth.signUp({
        email,
        password,
        options: { emailRedirectTo: `${origin()}/auth/callback` },
      })
      if (error) throw error
      return { needsConfirm: !data.session }
    },
    async signInWithGoogle(next = '/chat') {
      const { error } = await client().auth.signInWithOAuth({
        provider: 'google',
        options: { redirectTo: `${origin()}/auth/callback?next=${encodeURIComponent(next)}` },
      })
      if (error) throw error
      // 성공하면 구글 화면으로 이동하므로 여기서 더 할 일은 없다
    },
    async sendPasswordReset(email) {
      const { error } = await client().auth.resetPasswordForEmail(email, {
        redirectTo: `${origin()}/reset-password`,
      })
      if (error) throw error
    },
    async updatePassword(password) {
      const { error } = await client().auth.updateUser({ password })
      if (error) throw error
    },
    async signOut() {
      const { error } = await client().auth.signOut()
      if (error) throw error
    },
  }

  return <AuthContext.Provider value={{ ...state, ...actions }}>{children}</AuthContext.Provider>
}
