import { motion } from 'motion/react'
import { useMemo, useState, type ChangeEvent, type FormEvent } from 'react'
import PageHeading from '../components/garden/PageHeading'
import PopulationMap, { type MapFocus } from '../components/PopulationMap'
import { DONGS, GUS, SLOTS, byVisit, formatCount, homeOutlierNote, median, slotLabel, type DongFlow, type Slot } from '../lib/population'
import { rise, stagger } from '../lib/transitions'

const TOP = 10
const LABEL = 'font-dm-mono text-[10px] tracking-[.1em] text-sub uppercase'

export default function PopulationPage() {
  const [slot, setSlot] = useState<Slot>('afternoon')
  const [gu, setGu] = useState<string | null>(null)
  const [selectedName, setSelectedName] = useState(() => byVisit(DONGS, 'afternoon')[0].name)
  const [query, setQuery] = useState('')
  const [notFound, setNotFound] = useState('')
  const [focus, setFocus] = useState<MapFocus | null>(null)
  const [showAll, setShowAll] = useState(false)

  const ranked = useMemo(() => byVisit(DONGS, slot), [slot])
  const list = useMemo(() => (gu ? ranked.filter((d) => d.gu === gu) : ranked), [ranked, gu])
  const selected = DONGS.find((d) => d.name === selectedName)!

  function chooseGu(event: ChangeEvent<HTMLSelectElement>) {
    const next = event.target.value || null
    setGu(next)
    // 고른 동이 새 구에 없으면 그 구에서 가장 붐비는 동으로 옮긴다
    if (next && selected.gu !== next) setSelectedName(ranked.find((d) => d.gu === next)!.name)
  }

  function goToDong(dong: DongFlow) {
    setSelectedName(dong.name)
    if (gu && dong.gu !== gu) setGu(null)
    setFocus((prev) => ({ dong, id: (prev?.id ?? 0) + 1 }))
    setQuery('')
  }

  // 목록에서 고르면 입력값이 동 이름과 정확히 같아진다
  function changeQuery(event: ChangeEvent<HTMLInputElement>) {
    const text = event.target.value
    setQuery(text)
    setNotFound('')
    const found = DONGS.find((d) => d.name === text.trim())
    if (found) goToDong(found)
  }

  // Enter: "전포동"처럼 번호 없이 쓴 이름은 앞부분이 같은 첫 동(전포1동)으로 찾는다
  function submitQuery(event: FormEvent) {
    event.preventDefault()
    const text = query.trim()
    if (!text) return
    const stem = text.replace(/동$/, '')
    const found = stem ? DONGS.find((d) => d.name.startsWith(stem)) : undefined
    if (found) goToDong(found)
    else setNotFound(text)
  }

  return (
    <div className="mx-auto max-w-6xl px-[6vw] pt-[8vh] pb-[24vh] md:px-6">
      <PageHeading kicker="04 / Visitors" lead="WHERE PEOPLE" word="GATHER." accent="text-garden-clay">
        언제, 어느 동에 사람이 모일까요. 시간대별 방문 인구로 부산의 흐름을 살펴보세요.
      </PageHeading>

      <div className="mb-5 flex flex-wrap items-center gap-3">
        <div role="group" aria-label="시간대" className="flex rounded-full border border-line bg-surface p-1">
          {SLOTS.map((s) => (
            <button
              key={s.key}
              type="button"
              aria-pressed={slot === s.key}
              onClick={() => setSlot(s.key)}
              className={`rounded-full px-3.5 py-1.5 text-[13px] transition-colors ${
                slot === s.key ? 'bg-garden-deep text-garden-cream' : 'text-sub hover:text-fg'
              }`}
            >
              {s.label} <span className="font-dm-mono text-[10px] opacity-75">{s.hours}</span>
            </button>
          ))}
        </div>
        <select
          aria-label="구 선택"
          value={gu ?? ''}
          onChange={chooseGu}
          className="rounded-full border border-line bg-surface px-3.5 py-2 text-[13px] text-fg"
        >
          <option value="">부산 전체</option>
          {GUS.map((g) => (
            <option key={g}>{g}</option>
          ))}
        </select>
        <form onSubmit={submitQuery} role="search">
          <input
            aria-label="동 검색"
            list="population-dongs"
            value={query}
            onChange={changeQuery}
            placeholder="동 이름 검색"
            className="w-36 rounded-full border border-line bg-surface px-3.5 py-2 text-[13px] text-fg placeholder:text-sub"
          />
        </form>
        {notFound && (
          <p role="status" className="text-[13px] text-bad">
            '{notFound}' 동을 찾지 못했어요
          </p>
        )}
        <datalist id="population-dongs">
          {DONGS.map((d) => (
            <option key={d.name} value={d.name} />
          ))}
        </datalist>
      </div>

      <motion.div className="grid gap-4 lg:grid-cols-[1.45fr_1fr]" variants={stagger(0.1)} initial="hidden" animate="show">
        <motion.div variants={rise}>
          <PopulationMap
            slot={slot}
            gu={gu}
            selected={selected.name}
            onSelect={setSelectedName}
            focus={focus}
            className="h-[420px] lg:h-full lg:min-h-[600px]"
          />
        </motion.div>
        <motion.div variants={rise}>
          <DongDetail dong={selected} slot={slot} ranked={ranked} />
        </motion.div>
      </motion.div>

      <motion.section className="panel mt-4 p-5 md:p-7" variants={rise} initial="hidden" animate="show">
        <div className="mb-5 flex items-baseline justify-between gap-3">
          <h2 className="text-[17px] font-semibold text-fg">
            {gu ?? '부산'} {slotLabel(slot)} 방문 인구 순위
          </h2>
          <p className={LABEL}>{list.length}개 동</p>
        </div>
        <Ranking
          list={showAll ? list : list.slice(0, TOP)}
          slot={slot}
          selected={selected.name}
          onSelect={setSelectedName}
          max={list[0].visit[slot]}
        />
        {list.length > TOP && (
          <button
            type="button"
            onClick={() => setShowAll(!showAll)}
            className="mt-5 font-dm-mono text-[11px] tracking-[.06em] text-fg uppercase underline decoration-garden-rose underline-offset-4"
          >
            {showAll ? `상위 ${TOP}개만 보기` : `전체 ${list.length}개 동 보기`}
          </button>
        )}
      </motion.section>

      <footer className="mt-5 space-y-1.5 px-1 text-[12px] leading-[1.6] break-keep text-sub">
        <p>
          방문 인구: 부산시 생활인구 2023년 12개월 평균. 해당 시간대에 그 동에 머무는 평균 인구이며, 길을 지나간 사람 수(보행량)는
          아닙니다.
        </p>
        <p>
          이동건수: 부산시 시간대 행정동별 인구이동건수 2022년 4~6월 일평균. 사람 수가 아니며, 시간대별 구분이 뚜렷하지 않아 하루 합계만
          표시합니다.
        </p>
        <p>원의 위치는 행정동 경계가 아니라 대표 좌표입니다. 신호동은 생활인구 자료가 없어 제외했습니다.</p>
        <p>
          ※ 표시: 원본 자료의 주거 인구가 주민등록 인구와 크게 다른 동(40% 미만 또는 1.5배 초과, 6곳)입니다. 방문 인구 순위에는 영향이
          없습니다.
        </p>
      </footer>
    </div>
  )
}

function DongDetail({ dong, slot, ranked }: { dong: DongFlow; slot: Slot; ranked: DongFlow[] }) {
  const visit = dong.visit[slot]
  const rank = ranked.findIndex((d) => d.name === dong.name) + 1
  const ratio = visit / median(ranked.map((d) => d.visit[slot]))
  const peak = SLOTS.reduce((a, b) => (dong.visit[b.key] > dong.visit[a.key] ? b : a))
  const peakMax = dong.visit[peak.key]
  const peopleMax = Math.max(dong.visit.afternoon, dong.work, dong.home)
  const homeNote = homeOutlierNote(dong.name)

  return (
    <section className="panel h-full p-5 md:p-7" aria-live="polite">
      <p className={LABEL}>{dong.gu}</p>
      <h2 className="mt-1 font-display text-[34px] leading-tight font-semibold text-fg">{dong.name}</h2>

      <p className="mt-5 font-display text-[44px] leading-none font-semibold text-fg tabular-nums">
        {formatCount(visit)}
        <span className="ml-1 font-garden text-[15px] font-normal text-sub">명</span>
      </p>
      <p className="mt-2 text-[14px] text-sub">
        {slotLabel(slot)} 방문 인구 · {ranked.length}개 동 중 {rank}위 · 중앙값의 {ratio.toFixed(1)}배
      </p>

      <h3 className={`mt-7 mb-3 ${LABEL}`}>시간대별 방문 인구 · {peak.label}에 가장 많음</h3>
      <div className="space-y-2.5">
        {SLOTS.map((s) => (
          <Bar key={s.key} label={s.label} value={dong.visit[s.key]} max={peakMax} active={s.key === slot} />
        ))}
      </div>

      <h3 className={`mt-7 mb-3 ${LABEL}`}>이 동의 사람들</h3>
      <div className="space-y-2.5">
        <Bar label="방문" note="오후" value={dong.visit.afternoon} max={peopleMax} />
        <Bar label="직장" note="오후" value={dong.work} max={peopleMax} />
        <Bar label="주거" note={homeNote ? '심야 ※' : '심야'} value={dong.home} max={peopleMax} />
      </div>
      {homeNote && <p className="mt-2.5 text-[12px] leading-[1.6] break-keep text-garden-clay">※ {homeNote}</p>}

      <p className="mt-7 border-t border-line pt-4 text-[13px] text-sub">
        일평균 이동건수{' '}
        <span className="font-medium text-fg tabular-nums">{dong.moves === null ? '자료 없음' : `${formatCount(dong.moves)}건`}</span>
      </p>
    </section>
  )
}

function Bar({
  label,
  note,
  value,
  max,
  active = true,
}: {
  label: string
  note?: string
  value: number
  max: number
  active?: boolean
}) {
  return (
    <div className="grid grid-cols-[62px_1fr_56px] items-center gap-2.5 text-[13px]">
      <span className="text-fg">
        {label}
        {note && <span className="ml-1 text-[11px] text-sub">{note}</span>}
      </span>
      <span className="h-2.5">
        <span
          className={`block h-full rounded-r-[4px] transition-[width] duration-500 ${active ? 'bg-garden-leaf' : 'bg-garden-leaf/35'}`}
          style={{ width: `${(value / max) * 100}%` }}
        />
      </span>
      <span className="text-right text-fg tabular-nums">{formatCount(value)}</span>
    </div>
  )
}

function Ranking({
  list,
  slot,
  selected,
  onSelect,
  max,
}: {
  list: DongFlow[]
  slot: Slot
  selected: string
  onSelect: (name: string) => void
  max: number
}) {
  return (
    <ol className="space-y-0.5">
      {list.map((d, i) => (
        <li key={d.name}>
          <button
            type="button"
            aria-pressed={d.name === selected}
            onClick={() => onSelect(d.name)}
            className={`grid w-full grid-cols-[26px_112px_1fr_56px] items-center gap-2.5 rounded-lg px-2 py-2 text-left text-[13px] transition-colors md:grid-cols-[26px_170px_1fr_64px] ${
              d.name === selected ? 'bg-garden-sun/25' : 'hover:bg-garden-deep/5'
            }`}
          >
            <span className="font-dm-mono text-[11px] text-sub tabular-nums">{i + 1}</span>
            <span className="truncate text-fg">
              {d.name} <span className="text-[11px] text-sub">{d.gu}</span>
            </span>
            <span className="h-2.5">
              <span
                className="block h-full rounded-r-[4px] bg-garden-leaf transition-[width] duration-500"
                style={{ width: `${(d.visit[slot] / max) * 100}%` }}
              />
            </span>
            <span className="text-right text-fg tabular-nums">{formatCount(d.visit[slot])}</span>
          </button>
        </li>
      ))}
    </ol>
  )
}
