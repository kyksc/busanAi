import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { safeNext, useAuth } from '../auth/auth'

// 구글 로그인·가입 확인 메일에서 돌아오는 주소.
// Supabase 클라이언트가 주소의 code를 세션으로 바꾸면(detectSessionInUrl) user가 생기고, 원래 가려던 곳으로 보낸다
export default function AuthCallbackPage() {
  const { loading, user } = useAuth()
  const navigate = useNavigate()
  // 구글에서 취소하거나 링크가 잘못되면 주소에 error_description이 붙어 돌아온다
  const [urlError] = useState(() => {
    const search = new URLSearchParams(window.location.search)
    const hash = new URLSearchParams(window.location.hash.slice(1))
    return search.get('error_description') ?? hash.get('error_description') ?? ''
  })
  const [timedOut, setTimedOut] = useState('')
  const failed = urlError || timedOut

  useEffect(() => {
    if (urlError || loading) return
    if (user) {
      navigate(safeNext(new URLSearchParams(window.location.search).get('next')), { replace: true })
      return
    }
    // code 교환이 끝났는데도 로그인이 안 됐다면 링크가 만료됐거나 다른 브라우저에서 연 경우다
    const t = setTimeout(() => setTimedOut('로그인을 마치지 못했습니다. 링크가 만료됐거나 다른 브라우저에서 열었을 수 있습니다.'), 4000)
    return () => clearTimeout(t)
  }, [urlError, loading, user, navigate])

  return (
    <div className="p-16 text-center">
      {failed ? (
        <>
          <p className="text-bad">{failed}</p>
          <Link to="/login" className="mt-4 inline-block text-fg underline decoration-garden-rose underline-offset-4">
            로그인 다시 하기
          </Link>
        </>
      ) : (
        <p className="font-dm-mono text-[11px] tracking-[.08em] text-sub uppercase">Signing in…</p>
      )}
    </div>
  )
}
