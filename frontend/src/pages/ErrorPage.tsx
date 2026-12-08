import { Link, isRouteErrorResponse, useRouteError } from 'react-router'
import PageHeading from '../components/garden/PageHeading'

// 페이지를 그리다 예상 못 한 오류가 나면 하얀 화면 대신 이 화면을 보여 준다 (main.tsx의 errorElement).
// 헤더는 Layout이 그대로 그려 주므로 다른 페이지로 바로 이동할 수 있다.
export default function ErrorPage() {
  const error = useRouteError()
  // 배포 후 새 버전이 올라가 예전 페이지 파일을 못 받는 경우가 흔하다 → 새로고침이 답
  const chunkFailed = error instanceof Error && /dynamically imported module|Importing a module script/i.test(error.message)
  const detail = isRouteErrorResponse(error)
    ? `${error.status} ${error.statusText}`
    : error instanceof Error
      ? error.message
      : String(error)
  console.error('[ErrorPage]', error)

  return (
    <div className="mx-auto max-w-4xl px-[6vw] pt-[10vh] pb-[24vh] md:px-6">
      <PageHeading kicker="Oops / Something wilted" lead="A LITTLE" word="STORM." accent="text-garden-clay">
        {chunkFailed
          ? '사이트가 새 버전으로 바뀌었어요. 새로고침하면 다시 볼 수 있어요.'
          : '화면을 그리다 문제가 생겼어요. 새로고침하거나 다른 페이지로 이동해 주세요.'}
      </PageHeading>
      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          onClick={() => window.location.reload()}
          className="rounded-full bg-garden-deep px-6 py-3.5 font-dm-mono text-[11px] tracking-[.08em] text-garden-cream uppercase"
        >
          새로고침
        </button>
        <Link
          to="/"
          className="rounded-full border border-garden-deep/30 px-6 py-3.5 font-dm-mono text-[11px] tracking-[.08em] text-fg uppercase transition-colors hover:bg-garden-deep hover:text-garden-cream"
        >
          홈으로
        </Link>
      </div>
      {/* 개발 중에만 원인을 보여 준다 */}
      {import.meta.env.DEV && (
        <pre className="mt-8 overflow-x-auto rounded-2xl border border-line bg-surface p-4 font-dm-mono text-[12px] whitespace-pre-wrap text-sub">
          {detail}
        </pre>
      )}
    </div>
  )
}
