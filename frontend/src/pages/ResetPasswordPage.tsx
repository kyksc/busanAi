import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { authMessage, useAuth } from '../auth/auth'
import PageHeading from '../components/garden/PageHeading'

// 비밀번호 재설정 메일의 링크로 들어오는 화면. 링크가 임시 세션을 만들어 주므로 새 비밀번호만 받는다
export default function ResetPasswordPage() {
  const { loading, user, updatePassword } = useAuth()
  const navigate = useNavigate()
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (password !== confirm) {
      setError('비밀번호 확인이 일치하지 않습니다.')
      return
    }
    setBusy(true)
    setError('')
    try {
      await updatePassword(password)
      navigate('/chat', { replace: true })
    } catch (err) {
      setError(authMessage(err))
    } finally {
      setBusy(false)
    }
  }

  if (loading) {
    return <p className="p-16 text-center font-dm-mono text-[11px] tracking-[.08em] text-sub uppercase">Loading…</p>
  }
  if (!user) {
    return (
      <div className="p-16 text-center">
        <p className="text-sub">재설정 링크가 만료됐거나 잘못됐습니다.</p>
        <Link to="/login" className="mt-4 inline-block text-fg underline decoration-garden-rose underline-offset-4">
          링크 다시 받기
        </Link>
      </div>
    )
  }

  const field =
    'w-full rounded-2xl border border-line bg-garden-cream/80 px-4 py-3 text-[15px] text-fg outline-none focus:border-garden-leaf focus:ring-2 focus:ring-garden-leaf/25'

  return (
    <div className="mx-auto max-w-md px-[6vw] pt-[8vh] pb-[16vh] md:px-6">
      <PageHeading kicker="00 / Reset" lead="NEW" word="KEY." accent="text-garden-leaf">
        {user.email} 계정의 새 비밀번호를 정해 주세요.
      </PageHeading>
      <form onSubmit={handleSubmit} className="panel space-y-3 p-6 md:p-8" noValidate>
        <input
          type="password"
          autoComplete="new-password"
          minLength={6}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="새 비밀번호 (6자 이상)"
          aria-label="새 비밀번호"
          className={field}
        />
        <input
          type="password"
          autoComplete="new-password"
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
          placeholder="새 비밀번호 확인"
          aria-label="새 비밀번호 확인"
          className={field}
        />
        {error && (
          <p role="alert" className="text-[13px] text-bad">
            {error}
          </p>
        )}
        <button
          type="submit"
          disabled={busy || !password}
          className="mt-2 w-full rounded-full bg-garden-deep px-6 py-3.5 font-dm-mono text-[11px] tracking-[.08em] text-garden-cream uppercase transition-opacity disabled:opacity-30"
        >
          {busy ? '잠시만요…' : '비밀번호 바꾸기 →'}
        </button>
      </form>
    </div>
  )
}
