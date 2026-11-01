import { AnimatePresence, motion } from 'motion/react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import PageHeading from '../components/garden/PageHeading'
import { loadHistory, removeHistory } from '../lib/history'
import { EASE } from '../lib/transitions'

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
    <div className="mx-auto max-w-4xl px-[6vw] pt-[8vh] pb-[24vh] md:px-6">
      <PageHeading
        kicker="02 / Look back"
        lead="PAST"
        word="SEEDS."
        accent="text-garden-sun"
        aside={
          <button
            type="button"
            disabled={!canCompare}
            onClick={() => navigate(`/compare?ids=${selected.join(',')}`)}
            className="rounded-full bg-garden-deep px-6 py-3.5 font-dm-mono text-[11px] tracking-[.08em] text-garden-cream uppercase transition-opacity disabled:opacity-30"
          >
            비교하기 {selected.length}/{MAX_COMPARE} →
          </button>
        }
      >
        지금까지 심어 본 아이디어들입니다. 나란히 견주어 볼 결과를 2~3개 고르세요.
      </PageHeading>

      {items.length === 0 ? (
        <div className="rounded-[22px] border border-dashed border-garden-deep/25 bg-surface p-10 text-center text-[15px] text-sub">
          아직 심은 씨앗이 없습니다.{' '}
          <Link to="/chat" className="text-fg underline decoration-garden-rose underline-offset-4">
            채팅에서 분석을 시작하세요.
          </Link>
        </div>
      ) : (
        <ul className="space-y-2">
          <AnimatePresence initial={false}>
          {items.map((h, i) => {
            const checked = selected.includes(h.id)
            const disabled = !checked && selected.length >= MAX_COMPARE
            return (
              // layout: 항목이 삭제되면 아래 항목들이 부드럽게 올라와 빈자리를 채운다
              <motion.li
                key={h.id}
                layout
                className={`panel flex items-center gap-4 p-5 transition-shadow ${checked ? 'ring-2 ring-garden-leaf/60' : ''}`}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0, transition: { duration: 0.4, ease: EASE, delay: i * 0.04 } }}
                exit={{ opacity: 0, x: -16, transition: { duration: 0.2 } }}
                transition={{ layout: { duration: 0.35, ease: EASE } }}
              >
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={disabled}
                  onChange={() => toggle(h.id)}
                  className="size-4 shrink-0 cursor-pointer accent-[var(--good)] disabled:cursor-not-allowed"
                  aria-label={`${h.prediction.dong} ${h.prediction.category} 선택`}
                />
                <Link to={`/result/${h.id}`} className="group flex min-w-0 flex-1 items-center gap-4">
                  <span className="font-display text-[34px] leading-none font-semibold text-fg tabular-nums">
                    {h.prediction.score}
                  </span>
                  <span className="min-w-0">
                    <span className="block font-medium text-fg group-hover:underline group-hover:decoration-garden-rose group-hover:underline-offset-4">
                      {h.prediction.dong} · {h.prediction.category}
                    </span>
                    <span className="block truncate text-sm text-sub">“{h.question}”</span>
                    <span className="mt-1 block font-dm-mono text-[10px] tracking-[.06em] text-sub">
                      {new Date(h.createdAt).toLocaleString('ko-KR')}
                    </span>
                  </span>
                </Link>
                <button
                  type="button"
                  onClick={() => handleRemove(h.id)}
                  className="shrink-0 font-dm-mono text-[11px] tracking-[.06em] text-sub uppercase hover:text-bad"
                >
                  삭제
                </button>
              </motion.li>
            )
          })}
          </AnimatePresence>
        </ul>
      )}
    </div>
  )
}
