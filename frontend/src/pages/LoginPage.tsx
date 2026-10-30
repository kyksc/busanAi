import { useState, type FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { authMessage, safeNext, useAuth } from '../auth/auth'
import PageHeading from '../components/garden/PageHeading'

type Mode = 'login' | 'signup' | 'forgot'

const HEADINGS: Record<Mode, { lead: string; word: string; text: string }> = {
  login: { lead: 'WELCOME', word: 'BACK.', text: '로그인하면 채팅·이력·비교를 쓸 수 있습니다.' },
  signup: { lead: 'PLANT A', word: 'SEED.', text: '이메일로 가입하거나 구글 계정으로 바로 시작하세요.' },
  forgot: { lead: 'LOST', word: 'KEY?', text: '가입한 이메일로 비밀번호 재설정 링크를 보내 드립니다.' },
}

const field =
  'w-full rounded-2xl border border-line bg-garden-cream/80 px-4 py-3 text-[15px] text-fg outline-none placeholder:text-sub/60 focus:border-garden-leaf focus:ring-2 focus:ring-garden-leaf/25'

export default function LoginPage() {
  const { configured, signIn, signUp, signInWithGoogle, sendPasswordReset } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const next = safeNext(params.get('next'))
  const [mode, setMode] = useState<Mode>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  function switchMode(m: Mode) {
    setMode(m)
    setError('')
    setNotice('')
    setPassword('')
    setConfirm('')
  }

  async function run(task: () => Promise<void>) {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await task()
    } catch (e) {
      setError(authMessage(e))
    } finally {
      setBusy(false)
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (mode === 'signup' && password !== confirm) {
      setError('비밀번호 확인이 일치하지 않습니다.')
      return
    }
    run(async () => {
      if (mode === 'login') {
        await signIn(email, password)
        navigate(next, { replace: true })
      } else if (mode === 'signup') {
        const { needsConfirm } = await signUp(email, password)
        if (!needsConfirm) {
          navigate(next, { replace: true })
        } else {
          switchMode('login')
          setNotice(`${email}로 가입 확인 메일을 보냈습니다. 메일의 링크를 누른 뒤 로그인해 주세요.`)
        }
      } else {
        await sendPasswordReset(email)
        setNotice(`${email}로 비밀번호 재설정 링크를 보냈습니다. 메일함을 확인해 주세요.`)
      }
    })
  }

  const h = HEADINGS[mode]
  const disabled = busy || !configured

  return (
    <div className="mx-auto max-w-md px-[6vw] pt-[8vh] pb-[16vh] md:px-6">
      <PageHeading kicker="00 / Sign in" lead={h.lead} word={h.word} accent="text-garden-leaf">
        {h.text}
      </PageHeading>

      <div className="panel p-6 md:p-8">
        {!configured && (
          <p role="alert" className="mb-5 rounded-2xl bg-bad/10 px-4 py-3 text-[13px] leading-relaxed text-bad">
            로그인 설정이 없습니다. <code>frontend/.env</code>에 <code>VITE_SUPABASE_URL</code>과{' '}
            <code>VITE_SUPABASE_ANON_KEY</code>를 넣고 개발 서버를 다시 켜 주세요.
          </p>
        )}

        {mode !== 'forgot' && (
          <>
            <button
              type="button"
              disabled={disabled}
              onClick={() => run(() => signInWithGoogle(next))}
              className="flex w-full items-center justify-center gap-3 rounded-full border border-line bg-white/80 px-5 py-3 text-[14px] font-medium text-fg transition-colors hover:bg-white disabled:opacity-40"
            >
              <GoogleMark />
              구글로 계속하기
            </button>
            <div className="my-5 flex items-center gap-3 font-dm-mono text-[10px] tracking-[.1em] text-sub uppercase before:h-px before:flex-1 before:bg-line after:h-px after:flex-1 after:bg-line">
              or
            </div>
          </>
        )}

        <form onSubmit={handleSubmit} className="space-y-3" noValidate>
          <label className="block">
            <span className="mb-1.5 block font-dm-mono text-[10px] tracking-[.08em] text-sub uppercase">Email</span>
            <input
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              className={field}
            />
          </label>
          {mode !== 'forgot' && (
            <label className="block">
              <span className="mb-1.5 block font-dm-mono text-[10px] tracking-[.08em] text-sub uppercase">Password</span>
              <input
                type="password"
                autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                required
                minLength={6}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={mode === 'signup' ? '6자 이상' : ''}
                className={field}
              />
            </label>
          )}
          {mode === 'signup' && (
            <label className="block">
              <span className="mb-1.5 block font-dm-mono text-[10px] tracking-[.08em] text-sub uppercase">
                Confirm password
              </span>
              <input
                type="password"
                autoComplete="new-password"
                required
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
                className={field}
              />
            </label>
          )}

          {error && (
            <p role="alert" className="text-[13px] text-bad">
              {error}
            </p>
          )}
          {notice && (
            <p role="status" className="text-[13px] text-good">
              {notice}
            </p>
          )}

          <button
            type="submit"
            disabled={disabled || !email || (mode !== 'forgot' && !password)}
            className="mt-2 w-full rounded-full bg-garden-deep px-6 py-3.5 font-dm-mono text-[11px] tracking-[.08em] text-garden-cream uppercase transition-opacity disabled:opacity-30"
          >
            {busy ? '잠시만요…' : mode === 'login' ? '로그인 →' : mode === 'signup' ? '가입하기 →' : '재설정 링크 보내기 →'}
          </button>
        </form>

        <div className="mt-6 flex flex-wrap justify-between gap-2 text-[13px] text-sub">
          {mode === 'login' ? (
            <>
              <button type="button" onClick={() => switchMode('signup')} className="underline-offset-4 hover:text-fg hover:underline">
                처음이신가요? 가입하기
              </button>
              <button type="button" onClick={() => switchMode('forgot')} className="underline-offset-4 hover:text-fg hover:underline">
                비밀번호를 잊으셨나요?
              </button>
            </>
          ) : (
            <button type="button" onClick={() => switchMode('login')} className="underline-offset-4 hover:text-fg hover:underline">
              ← 로그인으로 돌아가기
            </button>
          )}
        </div>
      </div>
    </div>
  )
}

// 구글 브랜드 가이드의 "G" 로고 (네 가지 색)
function GoogleMark() {
  return (
    <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">
      <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.9 1.2 8 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
      <path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.9 1.2 8 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
      <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z" />
      <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
    </svg>
  )
}
