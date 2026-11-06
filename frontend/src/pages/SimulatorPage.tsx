import { motion } from 'motion/react'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import PageHeading from '../components/garden/PageHeading'
import ScoreMap from '../components/ScoreMap'
import ShapChart from '../components/ShapChart'
import { DONGS as FLOW_DONGS, formatCount } from '../lib/population'
import { loadSimData, scoreColor, toPrediction, type Score, type SimData } from '../lib/simulator'
import { rise, stagger } from '../lib/transitions'

const MAIN = 4 // 원래 학습 대상 4업종은 버튼으로, 나머지는 목록으로
const TOP = 10
const LABEL = 'font-dm-mono text-[10px] tracking-[.1em] text-sub uppercase'
const CONTROL = 'rounded-full border border-line bg-surface px-3.5 py-2 text-[13px] text-fg'
const shopType = (franchise: boolean) => (franchise ? '프랜차이즈' : '개인 가게')

export default function SimulatorPage() {
  const [data, setData] = useState<SimData | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    loadSimData()
      .then((d) => !cancelled && setData(d))
      .catch((err: unknown) => !cancelled && setError(err instanceof Error ? err.message : '점수표를 불러오지 못했습니다.'))
    return () => {
      cancelled = true
    }
  }, [])

  return (
    <div className="mx-auto max-w-6xl px-[6vw] pt-[8vh] pb-[24vh] md:px-6">
      <PageHeading kicker="05 / Simulator" lead="PICK YOUR" word="SPOT." accent="text-garden-leaf">
        업종과 가게 형태, 동네를 고르면 우리 모델이 학습한 생존 점수와 그 이유를 보여드려요.
      </PageHeading>
      {error && <p className="panel p-5 text-[14px] text-bad">{error}</p>}
      {!data && !error && <p className="panel p-5 text-[14px] text-sub">점수표를 불러오는 중…</p>}
      {data && <Simulator data={data} />}
    </div>
  )
}

function Simulator({ data }: { data: SimData }) {
  const [category, setCategory] = useState(data.categories[0])
  const [franchise, setFranchise] = useState(false)
  const [gu, setGu] = useState<string | null>(null)
  const [dong, setDong] = useState(() => data.ranked(data.categories[0], false)[0].dong.name)
  const [focus, setFocus] = useState<{ name: string; id: number } | null>(null)
  const [showAll, setShowAll] = useState(false)

  const ranked = data.ranked(category, franchise)
  const scores = useMemo(() => new Map(ranked.map((r) => [r.dong.name, r.score])), [ranked])
  const row = data.get(category, dong, franchise)
  const dongInfo = data.dongs.find((d) => d.name === dong)!
  const list = gu ? ranked.filter((r) => r.dong.gu === gu) : ranked
  const dongOptions = data.dongs.filter((d) => !gu || d.gu === gu)

  function chooseDong(name: string, move = false) {
    setDong(name)
    const next = data.dongs.find((d) => d.name === name)!
    if (gu && next.gu !== gu) setGu(null)
    if (move) setFocus((prev) => ({ name, id: (prev?.id ?? 0) + 1 }))
  }

  function chooseGu(next: string | null) {
    setGu(next)
    // 고른 동이 새 구에 없으면 그 구에서 점수가 가장 높은 동으로 옮긴다
    if (next && dongInfo.gu !== next) {
      const best = ranked.find((r) => r.dong.gu === next)
      setDong(best?.dong.name ?? data.dongs.find((d) => d.gu === next)!.name)
    }
  }

  return (
    <>
      <motion.section className="panel mb-4 space-y-4 p-5 md:p-6" variants={rise} initial="hidden" animate="show">
        <Field label="업종">
          <div className="flex flex-wrap items-center gap-2">
            {data.categories.slice(0, MAIN).map((c) => (
              <Chip key={c} active={category === c} onClick={() => setCategory(c)}>
                {c}
              </Chip>
            ))}
            <select
              aria-label="다른 업종"
              value={data.categories.indexOf(category) >= MAIN ? category : ''}
              onChange={(e) => e.target.value && setCategory(e.target.value)}
              className={`${CONTROL} ${data.categories.indexOf(category) >= MAIN ? 'border-garden-deep' : ''}`}
            >
              <option value="">다른 업종 {data.categories.length - MAIN}개…</option>
              {data.categories.slice(MAIN).map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          </div>
        </Field>

        <div className="flex flex-wrap gap-x-8 gap-y-4">
          <Field label="가게 형태">
            <div role="group" aria-label="가게 형태" className="flex rounded-full border border-line bg-surface p-1">
              {[false, true].map((f) => (
                <button
                  key={String(f)}
                  type="button"
                  aria-pressed={franchise === f}
                  onClick={() => setFranchise(f)}
                  className={`rounded-full px-3.5 py-1.5 text-[13px] transition-colors ${
                    franchise === f ? 'bg-garden-deep text-garden-cream' : 'text-sub hover:text-fg'
                  }`}
                >
                  {shopType(f)}
                </button>
              ))}
            </div>
          </Field>
          <Field label="구">
            <select aria-label="구 선택" value={gu ?? ''} onChange={(e) => chooseGu(e.target.value || null)} className={CONTROL}>
              <option value="">부산 전체</option>
              {data.gus.map((g) => (
                <option key={g}>{g}</option>
              ))}
            </select>
          </Field>
          <Field label="동">
            <select aria-label="동 선택" value={dong} onChange={(e) => chooseDong(e.target.value, true)} className={CONTROL}>
              {dongOptions.map((d) => {
                const s = scores.get(d.name)
                return (
                  <option key={d.name} value={d.name}>
                    {d.name}
                    {gu ? '' : ` (${d.gu})`} · {s === undefined ? '자료 부족' : `${s.toFixed(0)}점`}
                  </option>
                )
              })}
            </select>
          </Field>
        </div>
      </motion.section>

      <motion.div className="grid gap-4 lg:grid-cols-[1.3fr_1fr]" variants={stagger(0.1)} initial="hidden" animate="show">
        <motion.div variants={rise}>
          <ScoreMap
            scores={scores}
            title={`${category} · ${shopType(franchise)} 점수`}
            gu={gu}
            selected={dong}
            onSelect={(name) => chooseDong(name)}
            focus={focus}
            className="h-[420px] lg:h-full lg:min-h-[640px]"
          />
        </motion.div>
        <motion.div variants={rise} className="space-y-4">
          {row ? (
            <Result data={data} row={row} ranked={ranked} />
          ) : (
            <Empty
              dong={dongInfo.name}
              gu={dongInfo.gu}
              category={category}
              franchise={franchise}
              best={ranked.find((r) => r.dong.gu === dongInfo.gu)}
              onPick={(name) => chooseDong(name, true)}
            />
          )}
          <Flow dong={dong} />
        </motion.div>
      </motion.div>

      <motion.section className="panel mt-4 p-5 md:p-7" variants={rise} initial="hidden" animate="show">
        <div className="mb-5 flex items-baseline justify-between gap-3">
          <h2 className="text-[17px] font-semibold text-fg">
            {gu ?? '부산'} {category} · {shopType(franchise)} 점수 순위
          </h2>
          <p className={LABEL}>{list.length}개 동</p>
        </div>
        {list.length === 0 ? (
          <p className="text-[14px] text-sub">이 구에는 점수를 낼 만큼 자리가 있는 동이 없어요.</p>
        ) : (
          <Ranking list={showAll ? list : list.slice(0, TOP)} selected={dong} onSelect={(name) => chooseDong(name, true)} />
        )}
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
          점수: 2024년 12월 그 동에 있던 같은 업종 가게 자리마다 모델({data.modelVersion})로 1년 생존 확률을 예측하고, 동별 중앙값을 같은
          업종·같은 가게 형태의 다른 동들과 비교한 백분위(0~100)입니다. 업종끼리, 개인 가게와 프랜차이즈끼리는 비교할 수 없습니다.
        </p>
        <p>새로 여는 가게를 가정해 영업연수 0년, 면적은 업종 중앙값으로 넣었습니다. 같은 업종 자리가 5곳 미만인 동은 자료 부족으로 뺐습니다.</p>
        <p>요인은 SHAP 기여도 상위 3개이며, 값은 그 동 자리들의 중앙값입니다. 지도 경계는 행정동 경계(vuski/admdongkor 2026-07, 약 5m 단순화)입니다.</p>
      </footer>
    </>
  )
}

function Result({ data, row, ranked }: { data: SimData; row: Score; ranked: Score[] }) {
  const average = data.average(row.category, row.franchise)
  const prediction = toPrediction(row, average)
  const rank = ranked.indexOf(row) + 1
  const inGu = ranked.filter((r) => r.dong.gu === row.dong.gu)
  const other = data.get(row.category, row.dong.name, !row.franchise)
  const otherRanked = data.ranked(row.category, !row.franchise)
  const up = prediction.diffFromAvg >= 0

  return (
    <>
      <section className="panel p-5 md:p-7" aria-live="polite">
        <p className={LABEL}>
          {row.dong.gu} · {row.category} · {shopType(row.franchise)}
        </p>
        <h2 className="mt-1 font-display text-[34px] leading-tight font-semibold text-fg">{row.dong.name}</h2>

        <p className="mt-5 flex items-baseline gap-2">
          <span className="size-3.5 self-center rounded-full border border-garden-deep/40" style={{ background: scoreColor(row.score) }} />
          <span className="font-display text-[52px] leading-none font-semibold tracking-[-0.03em] text-fg tabular-nums">
            {prediction.score}
          </span>
          <span className="text-[16px] text-sub">점</span>
        </p>
        <p className="mt-2 text-[14px] text-sub">
          부산 {ranked.length}개 동 중 <b className="font-medium text-fg">{rank}위</b> · {row.dong.gu} {inGu.length}개 동 중{' '}
          <b className="font-medium text-fg">{inGu.indexOf(row) + 1}위</b>
        </p>
        <p className={`mt-1 text-[14px] ${up ? 'text-good' : 'text-bad'}`}>
          부산 {row.category} 평균보다 {up ? '+' : '−'}
          {Math.abs(prediction.diffFromAvg)}점
        </p>

        <dl className="mt-6 grid grid-cols-2 gap-3 border-t border-line pt-4 text-[13px]">
          <div>
            <dt className="text-sub">{shopType(!row.franchise)}라면</dt>
            <dd className="mt-0.5 text-fg tabular-nums">
              {other ? `${other.score.toFixed(1)}점 · ${otherRanked.indexOf(other) + 1}위` : '자료 부족'}
            </dd>
          </div>
          <div>
            <dt className="text-sub">점수를 낸 자리</dt>
            <dd className="mt-0.5 text-fg tabular-nums">같은 업종 {row.sites}곳</dd>
          </div>
        </dl>
      </section>
      <ShapChart key={`${row.category}|${row.dong.name}|${row.franchise}`} prediction={prediction} />
    </>
  )
}

function Empty({
  dong,
  gu,
  category,
  franchise,
  best,
  onPick,
}: {
  dong: string
  gu: string
  category: string
  franchise: boolean
  best: Score | undefined
  onPick: (name: string) => void
}) {
  return (
    <section className="panel p-5 md:p-7" aria-live="polite">
      <p className={LABEL}>
        {gu} · {category} · {shopType(franchise)}
      </p>
      <h2 className="mt-1 font-display text-[34px] leading-tight font-semibold text-fg">{dong}</h2>
      <p className="mt-5 text-[14px] leading-[1.6] break-keep text-sub">
        이 동에는 {category} 자리가 5곳 미만이라 점수를 내지 않았어요. 비교할 가게가 너무 적으면 점수가 흔들리기 때문이에요.
      </p>
      {best && (
        <button
          type="button"
          onClick={() => onPick(best.dong.name)}
          className="mt-4 rounded-full border border-line px-4 py-2 text-[13px] text-fg transition-colors hover:border-garden-deep/40"
        >
          {gu}에서 점수가 가장 높은 {best.dong.name} 보기 ({best.score.toFixed(0)}점)
        </button>
      )}
    </section>
  )
}

// 같은 동의 유동인구 (유동인구 페이지와 같은 자료). 점수 계산에 쓴 값이 아니라 참고용이다
function Flow({ dong }: { dong: string }) {
  const flow = FLOW_DONGS.find((d) => d.name === dong)
  if (!flow) return null
  const items = [
    { label: '방문', note: '오후', value: flow.visit.afternoon },
    { label: '직장', note: '오후', value: flow.work },
    { label: '주거', note: '심야', value: flow.home },
  ]
  return (
    <section className="panel p-5">
      <div className="mb-3 flex items-baseline justify-between gap-3">
        <h2 className="font-dm-mono text-[11px] tracking-[.08em] text-fg uppercase">이 동의 유동인구</h2>
        <Link to="/population" className="font-dm-mono text-[10px] tracking-[.06em] text-sub uppercase underline underline-offset-4 hover:text-fg">
          자세히
        </Link>
      </div>
      <dl className="grid grid-cols-3 gap-3 text-[13px]">
        {items.map((i) => (
          <div key={i.label}>
            <dt className="text-sub">
              {i.label} <span className="text-[11px]">{i.note}</span>
            </dt>
            <dd className="mt-0.5 font-medium text-fg tabular-nums">{formatCount(i.value)}명</dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 text-[11px] leading-[1.5] text-sub">2023 생활인구 평균. 참고용이며 점수에 직접 들어간 값은 아닙니다.</p>
    </section>
  )
}

function Ranking({ list, selected, onSelect }: { list: Score[]; selected: string; onSelect: (name: string) => void }) {
  return (
    <ol className="space-y-0.5">
      {list.map((r, i) => (
        <li key={r.dong.name}>
          <button
            type="button"
            aria-pressed={r.dong.name === selected}
            onClick={() => onSelect(r.dong.name)}
            className={`grid w-full grid-cols-[26px_112px_1fr_44px] items-center gap-2.5 rounded-lg px-2 py-2 text-left text-[13px] transition-colors md:grid-cols-[26px_170px_1fr_52px] ${
              r.dong.name === selected ? 'bg-garden-sun/25' : 'hover:bg-garden-deep/5'
            }`}
          >
            <span className="font-dm-mono text-[11px] text-sub tabular-nums">{i + 1}</span>
            <span className="truncate text-fg">
              {r.dong.name} <span className="text-[11px] text-sub">{r.dong.gu}</span>
            </span>
            <span className="h-2.5">
              <span
                className="block h-full rounded-r-[4px] transition-[width] duration-500"
                style={{ width: `${r.score}%`, background: scoreColor(r.score) }}
              />
            </span>
            <span className="text-right text-fg tabular-nums">{r.score.toFixed(1)}</span>
          </button>
        </li>
      ))}
    </ol>
  )
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <p className={`mb-2 ${LABEL}`}>{label}</p>
      {children}
    </div>
  )
}

function Chip({ active, onClick, children }: { active: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={`rounded-full border px-4 py-2 text-[13px] transition-colors ${
        active ? 'border-garden-deep bg-garden-deep text-garden-cream' : 'border-line bg-surface text-sub hover:text-fg'
      }`}
    >
      {children}
    </button>
  )
}
