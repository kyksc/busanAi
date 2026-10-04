import { Link } from 'react-router'

export default function NotFoundPage() {
  return (
    <div className="p-16 text-center">
      <p className="text-sub">페이지를 찾을 수 없습니다.</p>
      <Link to="/" className="mt-4 inline-block text-fg underline decoration-garden-rose underline-offset-4">
        홈으로
      </Link>
    </div>
  )
}
