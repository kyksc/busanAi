import { motion } from 'motion/react'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import PageHeading from '../components/garden/PageHeading'
import ScoreMap from '../components/ScoreMap'
import ShapChart from '../components/ShapChart'
import { useAuth } from '../auth/auth'
import { DONGS as FLOW_DONGS, formatCount, type BusanDong } from '../lib/population'
import {
  CITIES,
  GRADE_STEPS,
  cityName,
  formatRatio,
  loadSimData,
  ratioColor,
  toPrediction,
  type City,
  type Score,
  type SimData,
} from '../lib/simulator'
import { rise, stagger } from '../lib/transitions'
import { useExplain } from '../lib/useExplain'

const MAIN = 4 // 원래 학습 대상 4업종은 버튼으로, 나머지는 목록으로
const TOP = 10
const LABEL = 'font-dm-mono text-[10px] tracking-[.1em] text-sub uppercase'
const CONTROL = 'rounded-full border border-line bg-surface px-3.5 py-2 text-[13px] text-fg'
const shopType = (franchise: boolean) => (franchise ? '프랜차이즈' : '개인 가게')
const gradeOf = (ratio: number) => GRADE_STEPS.find((s) => ratio < s.max)!.label
const percent = (p: number) => `${(p * 100).toFixed(1)}%`

export default function SimulatorPage() {
  const [city, setCity] = useState<City>('busan')
  const [loaded, setLoaded] = useState<{ city: City; data: SimData } | null>(null)
  const [error, setError] = useState<{ city: City; message: string } | null>(null)
  const data = loaded?.city === city ? loaded.data : null
  const failed = error?.city === city ? error.message : ''

  useEffect(() => {
    let cancelled = false
    loadSimData(city)
      .then((d) => !cancelled && setLoaded({ city, data: d }))
      .catch((err: unknown) => !cancelled && setError({ city, message: err instanceof Error ? err.message : '점수표를 불러오지 못했습니다.' }))
    return () => {
      cancelled = true
    }
  }, [city])

  return (
    <div className="mx-auto max-w-6xl px-[6vw] pt-[8vh] pb-[24vh] md:px-6">
      <PageHeading kicker="05 / Simulator" lead="PICK YOUR" word="SPOT." accent="text-garden-leaf">
        업종과 가게 형태, 동네를 고르면 우리 모델이 예측한 폐업 위험과 그 이유를 보여드려요.
      </PageHeading>
      {data ? (
        <Simulator key={city} data={data} cityToggle={<CityToggle city={city} onChange={setCity} />} />
      ) : (
        <section className="panel space-y-4 p-5 md:p-6">
          <Field label="도시">
            <CityToggle city={city} onChange={setCity} />
          </Field>
          {failed ? (
            <p className="text-[14px] text-bad">{failed}</p>
          ) : (
            <p className="text-[14px] text-sub">{cityName(city)} 점수표를 불러오는 중…</p>
          )}
        </section>
      )}
    </div>
  )
}

// 동은 "구 동" id(SimDong.id)로 가리킨다. 서울은 같은 동 이름이 여러 구에 있다 (신사동 등)
function Simulator({ data, cityToggle }: { data: SimData; cityToggle: ReactNode }) {
  const [category, setCategory] = useState(data.categories[0])
  const [franchise, setFranchise] = useState(false)
  const [gu, setGu] = useState<string | null>(null)
  const [dong, setDong] = useState(() => data.ranked(data.categories[0], false)[0].dong.id)
  const [focus, setFocus] = useState<{ dong: string; seq: number } | null>(null)
  const [showAll, setShowAll] = useState(false)

  const ranked = data.ranked(category, franchise)
  const scores = useMemo(() => new Map(ranked.map((r) => [r.dong.id, r.ratio])), [ranked]) // 동 id → 배수
  const row = data.get(category, dong, franchise)
  const dongInfo = data.dong(dong)!
  const list = gu ? ranked.filter((r) => r.dong.gu === gu) : ranked
  const dongOptions = data.dongs.filter((d) => !gu || d.gu === gu)

  function chooseDong(id: string, move = false) {
    setDong(id)
    const next = data.dong(id)!
    if (gu && next.gu !== gu) setGu(null)
    if (move) setFocus((prev) => ({ dong: id, seq: (prev?.seq ?? 0) + 1 }))
  }

  function chooseGu(next: string | null) {
    setGu(next)
    // 고른 동이 새 구에 없으면 그 구에서 폐업 위험이 가장 낮은 동으로 옮긴다
    if (next && dongInfo.gu !== next) {
      const best = ranked.find((r) => r.dong.gu === next)
      setDong(best?.dong.id ?? data.dongs.find((d) => d.gu === next)!.id)
    }
  }

  return (
    <>
      <motion.section className="panel mb-4 space-y-4 p-5 md:p-6" variants={rise} initial="hidden" animate="show">
        <Field label="도시">{cityToggle}</Field>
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
              <option value="">{data.cityName} 전체</option>
              {data.gus.map((g) => (
                <option key={g}>{g}</option>
              ))}
            </select>
          </Field>
          <Field label="동">
            <select aria-label="동 선택" value={dong} onChange={(e) => chooseDong(e.target.value, true)} className={CONTROL}>
              {dongOptions.map((d) => {
                const s = scores.get(d.id)
                return (
                  <option key={d.id} value={d.id}>
                    {d.name}
                    {gu ? '' : ` (${d.gu})`} · {s === undefined ? '자료 부족' : `${formatRatio(s)} ${gradeOf(s)}`}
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
            city={data.city}
            cityName={data.cityName}
            scores={scores}
            title={`${category} · ${shopType(franchise)} 폐업 위험`}
            steps={GRADE_STEPS}
            colorOf={ratioColor}
            formatValue={(v) => `${formatRatio(v)} · ${gradeOf(v)}`}
            gu={gu}
            selected={dong}
            onSelect={(id) => chooseDong(id)}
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
              note={dongInfo.note}
              gu={dongInfo.gu}
              category={category}
              franchise={franchise}
              best={ranked.find((r) => r.dong.gu === dongInfo.gu)}
              onPick={(id) => chooseDong(id, true)}
            />
          )}
          {data.city === 'busan' && <Flow dong={dongInfo.name} />}
        </motion.div>
      </motion.div>

      <motion.section className="panel mt-4 p-5 md:p-7" variants={rise} initial="hidden" animate="show">
        <div className="mb-5 flex items-baseline justify-between gap-3">
          <h2 className="text-[17px] font-semibold text-fg">
            {gu ?? data.cityName} {category} · {shopType(franchise)} 폐업 위험 낮은 순
          </h2>
          <p className={LABEL}>{list.length}개 동</p>
        </div>
        {list.length === 0 ? (
          <p className="text-[14px] text-sub">이 구에는 점수를 낼 만큼 자리가 있는 동이 없어요.</p>
        ) : (
          <Ranking list={showAll ? list : list.slice(0, TOP)} selected={dong} onSelect={(id) => chooseDong(id, true)} />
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
          폐업 위험: 2024년 12월 그 동에 있던 같은 업종 가게 자리마다 모델({data.modelVersion})로 1년 안 폐업 확률을 예측해 동 평균을 내고,
          자리가 적을수록 업종 평균 쪽으로 당겼습니다 ((자리 수 × 동 평균 + 20 × 업종 평균) ÷ (자리 수 + 20)). 배수는 이 값을 같은 도시·업종·가게
          형태의 평균으로 나눈 것이고, 등급 경계는 0.8 / 0.95 / 1.05 / 1.2배입니다. 업종끼리, 도시끼리, 개인 가게와 프랜차이즈끼리는 비교할 수
          없습니다.
        </p>
        <p>
          새로 여는 가게를 가정해 영업연수 0년, 면적은 업종 중앙값으로 넣었습니다. 같은 업종 자리가 20곳 미만인 동은 참고용으로 표시하고, 5곳
          미만인 동은 자료 부족으로 뺐습니다. 생활인구(2024 일평균, 거주·직장·방문 합)는 점수에 섞지 않은 참고 값입니다.
        </p>
        <p>
          요인은 SHAP 기여도 상위 3개이며, 값은 그 동 자리들의 중앙값입니다. AI 분석은 요인을 Gemini가 문장으로 풀어 쓴 것으로, 아직 예전 점수(0~100) 기준입니다. 지도
          경계는 행정동 경계(vuski/admdongkor 2026-07, 약 5m 단순화)입니다.
          {data.city === 'seoul' && ' 동대문구 용신동은 2026-07 경계에서 나뉜 신설동·용두동을 합친 영역에 칠했습니다.'}
        </p>
      </footer>
    </>
  )
}

function Result({ data, row, ranked }: { data: SimData; row: Score; ranked: Score[] }) {
  const average = data.average(row.category, row.franchise)
  const prediction = toPrediction(row, average)
  const rank = ranked.indexOf(row) + 1
  const inGu = ranked.filter((r) => r.dong.gu === row.dong.gu)
  const other = data.get(row.category, row.dong.id, !row.franchise)
  const otherRanked = data.ranked(row.category, !row.franchise)

  return (
    <>
      <section className="panel p-5 md:p-7" aria-live="polite">
        <p className={LABEL}>
          {row.dong.gu} · {row.category} · {shopType(row.franchise)}
        </p>
        <h2 className="mt-1 font-display text-[30px] leading-tight font-semibold text-fg">
          {row.dong.name}
          {row.dong.note && <span className="ml-2 align-middle text-[13px] font-normal text-sub">{row.dong.note}</span>}
        </h2>
        <p className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[14px] text-sub">
          <span className="size-3 rounded-full border border-garden-deep/40" style={{ background: ratioColor(row.ratio) }} />
          <b className="font-semibold text-fg">폐업 위험 {row.grade}</b>
          <span>
            · {row.category} 평균의 <b className="font-medium text-fg tabular-nums">{formatRatio(row.ratio)}</b>
          </span>
          {row.reference && <ReferenceBadge />}
        </p>
        <p className="mt-1 text-[13px] text-sub">
          {data.cityName} {ranked.length}개 동 중 위험 낮은 순 <b className="font-medium text-fg">{rank}위</b>
          {row.pop && (
            <>
              {' '}
              · 생활인구 <b className="font-medium text-fg">{row.pop.level}</b>
              <span className="tabular-nums"> (하루 {row.pop.daily.toLocaleString('ko-KR')}명)</span>
            </>
          )}
        </p>

        <div className="mt-5 border-t border-line pt-4">
          <p className={LABEL}>AI 분석</p>
          <AiExplain data={data} row={row} />
        </div>

        <details className="group mt-5 border-t border-line pt-3">
          <summary className="flex cursor-pointer list-none items-center justify-between text-[13px] text-sub hover:text-fg">
            자세히 보기
            <span className="font-dm-mono text-[12px] transition-transform group-open:rotate-45">+</span>
          </summary>
          <dl className="mt-3 grid grid-cols-2 gap-3 text-[13px]">
            <div>
              <dt className="text-sub">1년 안 폐업 확률</dt>
              <dd className={`mt-0.5 tabular-nums ${row.ratio <= 1 ? 'text-good' : 'text-bad'}`}>
                {percent(row.risk)} <span className="text-sub">(평균 {percent(row.avgRisk)})</span>
              </dd>
            </div>
            <div>
              <dt className="text-sub">{row.dong.gu} 안 순위</dt>
              <dd className="mt-0.5 text-fg tabular-nums">
                {inGu.length}개 동 중 {inGu.indexOf(row) + 1}위
              </dd>
            </div>
            <div>
              <dt className="text-sub">{shopType(!row.franchise)}라면</dt>
              <dd className="mt-0.5 text-fg tabular-nums">
                {other ? `${formatRatio(other.ratio)} ${other.grade} · ${otherRanked.indexOf(other) + 1}위` : '자료 부족'}
              </dd>
            </div>
            <div>
              <dt className="text-sub">점수를 낸 자리</dt>
              <dd className="mt-0.5 text-fg tabular-nums">
                같은 업종 {row.sites}곳{row.reference && <span className="text-sub"> (20곳 미만 참고용)</span>}
              </dd>
            </div>
          </dl>
        </details>
      </section>
      <ShapChart key={`${row.category}|${row.dong.id}|${row.franchise}`} prediction={prediction} />
    </>
  )
}

// AI 분석 문단: 버튼을 눌러야 부른다 (동을 바꿀 때마다 자동으로 부르지 않음).
// 부산·서울에 같은 이름의 동이 있어(중앙동 등) 도시·구를 같이 보낸다. 안 보내면 백엔드가 어느 동인지 되물어 422
function AiExplain({ data, row }: { data: SimData; row: Score }) {
  const { user } = useAuth()
  const { state, run } = useExplain(
    user ? { dong: row.dong.name, category: row.category, franchise: row.franchise, city: data.city === 'seoul' ? '서울' : '부산', gu: row.dong.gu } : null,
  )
  const text = 'mt-2 text-[14px] leading-[1.7] break-keep'

  if (!user) {
    return (
      <p className={`${text} text-sub`}>
        <Link to="/login?next=/simulator" className="text-fg underline decoration-garden-rose underline-offset-4">
          로그인
        </Link>
        하면 AI 설명을 볼 수 있어요.
      </p>
    )
  }
  switch (state.status) {
    case 'idle':
      return (
        <div className="mt-2 flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={run}
            className="rounded-full bg-garden-deep px-4 py-2 text-[13px] text-garden-cream transition-opacity hover:opacity-90"
          >
            AI 설명 보기
          </button>
          <span className="text-[12px] text-sub">10~20초쯤 걸려요</span>
        </div>
      )
    case 'loading':
      return (
        <p className={`${text} flex items-center gap-2 text-sub`} role="status">
          <span className="size-2 animate-pulse rounded-full bg-garden-leaf" />
          AI가 {row.dong.name} {row.category} 점수를 풀어 쓰는 중이에요… (10~20초)
        </p>
      )
    case 'done':
      return <p className={`${text} whitespace-pre-wrap text-fg`}>{state.reply}</p>
    case 'error':
      return (
        <div className="mt-2 space-y-2" role="alert">
          <p className="text-[14px] text-bad">AI 설명을 받지 못했어요. {state.message}</p>
          <button
            type="button"
            onClick={run}
            className="rounded-full border border-line px-4 py-1.5 text-[13px] text-fg transition-colors hover:border-garden-deep/40"
          >
            다시 시도
          </button>
        </div>
      )
  }
}

function Empty({
  dong,
  note,
  gu,
  category,
  franchise,
  best,
  onPick,
}: {
  dong: string
  note?: string
  gu: string
  category: string
  franchise: boolean
  best: Score | undefined
  onPick: (id: string) => void
}) {
  return (
    <section className="panel p-5 md:p-7" aria-live="polite">
      <p className={LABEL}>
        {gu} · {category} · {shopType(franchise)}
      </p>
      <h2 className="mt-1 font-display text-[30px] leading-tight font-semibold text-fg">
        {dong}
        {note && <span className="ml-2 align-middle text-[13px] font-normal text-sub">{note}</span>}
      </h2>
      <p className="mt-5 text-[14px] leading-[1.6] break-keep text-sub">
        이 동에는 {category} 자리가 5곳 미만이라 폐업 위험을 내지 않았어요. 비교할 가게가 너무 적으면 값이 흔들리기 때문이에요.
      </p>
      {best && (
        <button
          type="button"
          onClick={() => onPick(best.dong.id)}
          className="mt-4 rounded-full border border-line px-4 py-2 text-[13px] text-fg transition-colors hover:border-garden-deep/40"
        >
          {gu}에서 폐업 위험이 가장 낮은 {best.dong.name} 보기 ({formatRatio(best.ratio)} {best.grade})
        </button>
      )}
    </section>
  )
}

// 같은 동의 유동인구 (유동인구 페이지와 같은 자료). 점수 계산에 쓴 값이 아니라 참고용이다
function Flow({ dong }: { dong: string }) {
  const flow = (FLOW_DONGS.busan as BusanDong[]).find((d) => d.name === dong)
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

function Ranking({ list, selected, onSelect }: { list: Score[]; selected: string; onSelect: (id: string) => void }) {
  return (
    <ol className="space-y-0.5">
      {list.map((r, i) => (
        <li key={r.dong.id}>
          <button
            type="button"
            aria-pressed={r.dong.id === selected}
            onClick={() => onSelect(r.dong.id)}
            className={`grid w-full grid-cols-[26px_112px_1fr_44px] items-center gap-2.5 rounded-lg px-2 py-2 text-left text-[13px] transition-colors md:grid-cols-[26px_170px_1fr_52px] ${
              r.dong.id === selected ? 'bg-garden-sun/25' : 'hover:bg-garden-deep/5'
            }`}
          >
            <span className="font-dm-mono text-[11px] text-sub tabular-nums">{i + 1}</span>
            <span className="truncate text-fg">
              {r.dong.name} <span className="text-[11px] text-sub">{r.dong.gu}</span>
              {r.reference && <span className="ml-1 text-[10px] text-sub">참고용</span>}
            </span>
            <span className="h-2.5">
              <span
                className="block h-full rounded-r-[4px] transition-[width] duration-500"
                // 막대 길이: 배수 1.5배 → 0, 1배(평균) → 절반, 0.5배 → 끝까지. 길수록 덜 위험
                style={{ width: `${barWidth(r.ratio)}%`, background: ratioColor(r.ratio) }}
              />
            </span>
            <span className="text-right text-fg tabular-nums">{formatRatio(r.ratio)}</span>
          </button>
        </li>
      ))}
    </ol>
  )
}

const barWidth = (ratio: number) => Math.min(100, Math.max(2, (1.5 - ratio) * 100))

function ReferenceBadge() {
  return (
    <span
      title="같은 업종 자리가 20곳 미만이라 값이 흔들릴 수 있어요"
      className="rounded-full border border-line px-2 py-0.5 font-dm-mono text-[10px] tracking-[.04em] text-sub"
    >
      참고용
    </span>
  )
}

function CityToggle({ city, onChange }: { city: City; onChange: (city: City) => void }) {
  return (
    <div role="group" aria-label="도시" className="inline-flex rounded-full border border-line bg-surface p-1">
      {CITIES.map((c) => (
        <button
          key={c.id}
          type="button"
          aria-pressed={city === c.id}
          onClick={() => onChange(c.id)}
          className={`rounded-full px-3.5 py-1.5 text-[13px] transition-colors ${
            city === c.id ? 'bg-garden-deep text-garden-cream' : 'text-sub hover:text-fg'
          }`}
        >
          {c.name}
        </button>
      ))}
    </div>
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
