import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { loadHistory, removeHistory } from '../lib/history'

const MAX_COMPARE = 3

export default function HistoryPage() {
  const [items, setItems] = useState(loadHistory)
  const [selected, setSelected] = useState<string[]>([])
  const navigate = useNavigate()

  function toggle(id: string) {
    setSelected((prev) =>
      prev.includes(id)
        ? prev.filter((s) => s !== id)
        : prev.length < MAX_COMPARE
          ? [...prev, id]
          : prev,
    )
  }

  function handleRemove(id: string) {
    removeHistory(id)
    setItems(loadHistory())
    setSelected((prev) => prev.filter((s) => s !== id))
  }

  const canCompare = selected.length >= 2

  return (
    <div className="mx-auto max-w-4xl p-4">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-fg">과거 이력</h1>
          <p className="text-sm text-sub">비교할 결과를 2~3개 선택하세요.</p>
        </div>
        <button
          type="button"
          disabled={!canCompare}
          onClick={() => navigate(`/compare?ids=${selected.join(',')}`)}
          className="rounded-full bg-fg px-4 py-2 text-sm font-medium text-bg disabled:opacity-30"
        >
          비교하기 ({selected.length}/{MAX_COMPARE})
        </button>
      </div>

      {items.length === 0 ? (
        <div className="rounded-[22px] border border-dashed border-line p-8 text-center text-sm text-sub">
          아직 분석 이력이 없습니다.{' '}
          <Link to="/chat" className="text-accent underline underline-offset-4">
            채팅에서 분석을 시작하세요.
          </Link>
        </div>
      ) : (
        <ul className="space-y-2">
          {items.map((h) => {
            const checked = selected.includes(h.id)
            const disabled = !checked && selected.length >= MAX_COMPARE
            return (
              <li key={h.id} className="panel flex items-center gap-3 p-4">
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={disabled}
                  onChange={() => toggle(h.id)}
                  className="h-4 w-4 accent-[var(--accent)]"
                  aria-label={`${h.prediction.dong} ${h.prediction.category} 선택`}
                />
                <Link to={`/result/${h.id}`} className="flex-1">
                  <p className="font-medium text-fg">
                    {h.prediction.dong} · {h.prediction.category}
                    <span className="ml-2 text-accent tabular-nums">{h.prediction.score}점</span>
                  </p>
                  <p className="text-sm text-sub">
                    “{h.question}” · {new Date(h.createdAt).toLocaleString('ko-KR')}
                  </p>
                </Link>
                <button
                  type="button"
                  onClick={() => handleRemove(h.id)}
                  className="text-sm text-sub hover:text-bad"
                >
                  삭제
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
