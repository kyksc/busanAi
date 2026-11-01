import { animate, motion, useMotionValueEvent, useReducedMotion, useScroll, type AnimationPlaybackControls } from 'motion/react'
import { useEffect, useRef, useState, type CSSProperties } from 'react'
import { Link } from 'react-router'
import { AccountMenu } from '../components/Layout'
import GardenCanvas from '../components/garden/GardenCanvas'
import { GARDEN, STAGE_COUNT } from '../components/garden/scenes'
import { EASE } from '../lib/transitions'

const MotionLink = motion.create(Link)

interface Stage {
  nav: string
  kicker: string
  lead: string // 제목 첫 줄
  pre?: string // 둘째 줄에서 강조 단어 앞
  word: string // 이탤릭 강조 단어
  body: string
  accent: string // 강조 단어 색 (Tailwind 클래스)
}

const STAGES: Stage[] = [
  {
    nav: '01 IDEA',
    kicker: '01 / Start small',
    lead: 'PLANT YOUR',
    word: 'BUSINESS.',
    body: '모든 가게는 누군가 마음속에 심은 작은 씨앗에서 시작됩니다.',
    accent: 'text-garden-rose',
  },
  {
    nav: '02 RESEARCH',
    kicker: '02 / Learn the ground',
    lead: 'ROOT INTO',
    pre: 'THE ',
    word: 'WHY.',
    body: '어떤 동네에서, 어떤 사람에게, 왜 필요한지. 뿌리는 질문을 많이 할수록 더 단단해집니다.',
    accent: 'text-garden-sun',
  },
  {
    nav: '03 PLAN',
    kicker: '03 / Draw the shape',
    lead: 'MAKE A',
    word: 'PLAN.',
    body: '줄기는 방향을 만들고, 가지는 선택지를 만듭니다. 계획에 줄기와 가지를 추가합니다.',
    accent: 'text-garden-sky',
  },
  {
    nav: '04 FUNDING',
    kicker: '04 / Feed the dream',
    lead: 'WATER THE',
    word: 'FUTURE.',
    body: '정보는 새싹을 움직이게 하는 물입니다. 다양하고 많은 정보가 닿으면, 성장은 자연스러워집니다.',
    accent: 'text-garden-rose',
  },
  {
    nav: '05 OPEN',
    kicker: '05 / Let it live',
    lead: 'NOW,',
    word: 'BLOOM.',
    body: '아이디어가 한 그루의 나무가 되었습니다. 그 아래에서 당신의 이야기, 그리고 희망찬 내일이 시작됩니다.',
    accent: 'text-garden-leaf',
  },
]

const reveal = {
  hidden: { opacity: 0, y: 24 },
  show: { opacity: 1, y: 0, transition: { duration: 0.8, ease: EASE } },
}

// 첫 제목의 T: "PLAN"에 새싹처럼 솟아 "PLANT"가 된다 (계획이 자라 심기가 된다).
// PLAN과 같은 색으로 올라온 뒤, 천천히 강조색으로 물든다.
// 첫 단계로 돌아올 때마다 HomePage가 key를 바꿔 새로 마운트하므로 처음부터 다시 재생된다.
//
// variants/initial 방식이 아니라 animate()를 직접 부른다. Layout의 AnimatePresence(initial={false})가
// 페이지 안에서 나중에 마운트되는 motion 요소의 등장 애니메이션을 건너뛰게 해서, 재마운트해도 재생되지 않았다.
function SproutT() {
  const ref = useRef<HTMLSpanElement>(null)
  const reduce = useReducedMotion()

  useEffect(() => {
    const el = ref.current
    if (!el || reduce) return
    const rise = animate(
      el,
      { opacity: [0, 1], y: ['0.45em', '0em'], scaleY: [0.2, 1] },
      { delay: 0.75, duration: 0.7, ease: EASE },
    )
    // 다 올라온 뒤 잠시 PLAN 색으로 머물다가 약 2.5초에 걸쳐 물든다
    const tint = animate(
      el,
      { color: [GARDEN.deep, GARDEN.deep, GARDEN.rose] },
      { delay: 0.75, duration: 3.4, times: [0, 0.3, 1], ease: 'easeInOut' },
    )
    return () => {
      rise.stop()
      tint.stop()
    }
  }, [reduce])

  // 동작 줄이기면 연출 없이 처음부터 물든 T로 보인다
  if (reduce) return <span className="text-garden-rose">T</span>
  // 첫 프레임부터 숨겨 두어 애니메이션 시작 전에 T가 번쩍 보이지 않게 한다
  return (
    <span ref={ref} className="inline-block origin-bottom" style={{ opacity: 0, color: GARDEN.deep }}>
      T
    </span>
  )
}

export default function HomePage() {
  const targetRef = useRef(0)
  const sunRequestsRef = useRef(0)
  const panelRefs = useRef<(HTMLElement | null)[]>([])
  const copyRefs = useRef<(HTMLElement | null)[]>([]) // 캔버스가 글 영역을 피해 그리도록 넘긴다
  const [active, setActive] = useState(0)
  const activeRef = useRef(0)
  // 첫 단계(01)로 돌아올 때마다 올려서 PLANT의 T 연출을 처음부터 다시 재생한다.
  // 다른 페이지에서 홈으로 돌아오면 HomePage가 새로 마운트되므로 그때도 재생된다.
  const [sproutKey, setSproutKey] = useState(0)

  // 페이지 전체 스크롤 진행도(0~1) → 장면 위치(0~4)
  const { scrollYProgress } = useScroll()
  useMotionValueEvent(scrollYProgress, 'change', (v) => {
    targetRef.current = v * (STAGE_COUNT - 1)
    const next = Math.round(targetRef.current)
    if (next === 0 && activeRef.current !== 0) setSproutKey((k) => k + 1)
    activeRef.current = next
    setActive(next)
  })

  const reduceMotion = useReducedMotion()
  const scrollAnim = useRef<AnimationPlaybackControls | null>(null)

  // 단계 스냅은 홈에서만. 나가면 반드시 떼어야 다른 페이지 스크롤이 걸리지 않는다
  useEffect(() => {
    const root = document.documentElement
    root.classList.add('garden-snap')
    // 목록 이동 중에 사용자가 직접 스크롤하면 이동을 멈추고 스냅을 되돌린다
    const interrupt = () => {
      if (!scrollAnim.current) return
      scrollAnim.current.stop()
      scrollAnim.current = null
      root.classList.add('garden-snap')
    }
    window.addEventListener('wheel', interrupt, { passive: true })
    window.addEventListener('touchstart', interrupt, { passive: true })
    return () => {
      window.removeEventListener('wheel', interrupt)
      window.removeEventListener('touchstart', interrupt)
      scrollAnim.current?.stop() // 다른 페이지로 나간 뒤 onComplete가 스냅을 다시 붙이지 않도록
      root.classList.remove('garden-snap')
    }
  }, [])

  const onDarkGround = active === STAGES.length - 1
  // 좌측 목록 이동: 브라우저 기본 smooth 스크롤은 너무 빨라서 Motion으로 천천히 이동한다
  const goTo = (i: number) => {
    const el = panelRefs.current[i]
    if (!el) return
    const from = window.scrollY
    const to = el.getBoundingClientRect().top + from
    if (reduceMotion) return window.scrollTo({ top: to, behavior: 'instant' })

    const root = document.documentElement
    scrollAnim.current?.stop()
    // 스냅이 켜져 있으면 매 프레임 가장 가까운 단계로 끌려가 튀므로 이동하는 동안만 끈다
    root.classList.remove('garden-snap')
    const stages = Math.abs(to - from) / window.innerHeight
    scrollAnim.current = animate(from, to, {
      duration: Math.min(2.4, 1.2 + stages * 0.3), // 멀리 갈수록 조금 더 길게 (1.2~2.4초)
      // 천천히 출발해 천천히 멈춘다 (EASE는 출발이 급해 초반에 확 튀어나간다)
      ease: [0.65, 0, 0.35, 1],
      onUpdate: (v) => window.scrollTo({ top: v, behavior: 'instant' }),
      onComplete: () => {
        scrollAnim.current = null
        root.classList.add('garden-snap')
      },
    })
  }
  const addSun = () => sunRequestsRef.current++

  return (
    // --ground: 모든 단계가 함께 쓰는 땅 경계선 (scenes.ts의 groundLine과 같은 식: 화면 높이 × 0.67 + 44px)
    <div
      className="overflow-x-clip bg-garden-cream font-garden text-garden-deep"
      style={{ '--ground': 'calc(67dvh + 44px)' } as CSSProperties}
    >
      <GardenCanvas targetRef={targetRef} sunRequestsRef={sunRequestsRef} copyRefs={copyRefs} />
      <div className="garden-wash pointer-events-none fixed inset-0 z-[1]" />

      {/* 홈 전용 헤더. multiply로 뒤 그림 색과 섞여 종이에 인쇄한 느낌 */}
      <header className="fixed top-0 z-30 flex w-full items-center justify-between px-[6vw] py-[19px] mix-blend-multiply md:px-[4vw] md:py-6">
        {/* 브랜드 이름 풀이. 페이지의 소제목들(01 / START SMALL 등)과 같은 DM Mono 대문자 결 */}
        <Link to="/" aria-label="BIZU 홈" className="flex flex-col leading-none">
          <span className="font-display text-[22px] font-bold md:text-[25px]">BIZU</span>
          <span className="mt-1.5 font-dm-mono text-[8px] tracking-[.16em] uppercase opacity-70 md:text-[9px]">
            BIS + YOU
          </span>
        </Link>
        <div className="flex items-center gap-6 font-dm-mono text-[10px] tracking-[.08em] uppercase">
          <span className="hidden lg:inline">A garden for first businesses</span>
          <nav className="flex gap-4">
            <Link to="/chat" className="hover:underline">채팅</Link>
            <Link to="/history" className="hover:underline">이력</Link>
            <Link to="/compare" className="hover:underline">비교</Link>
          </nav>
          <AccountMenu />
        </div>
      </header>

      {/* 단계 표시: 데스크톱은 왼쪽 목록, 모바일은 오른쪽 아래 점 */}
      <nav
        aria-label="Business garden stages"
        className="fixed right-[5vw] bottom-[25px] z-30 flex gap-2 md:top-1/2 md:right-auto md:bottom-auto md:left-[4vw] md:grid md:-translate-y-1/2 md:gap-[11px]"
      >
        {STAGES.map((s, i) => (
          <button
            key={s.nav}
            type="button"
            onClick={() => goTo(i)}
            aria-current={active === i ? 'step' : undefined}
            aria-label={s.nav}
            className={`cursor-pointer text-left font-dm-mono tracking-[.08em] transition duration-300 max-md:size-[9px] max-md:rounded-full max-md:border max-md:text-[0px] md:text-[10px] md:before:mr-[9px] md:before:inline-block md:before:size-[7px] md:before:rounded-full md:before:bg-current md:before:content-[''] ${
              // 모바일 점은 화면 아래 땅 위에 놓인다. 마지막 장면은 땅이 짙어서 크림색으로 바꾼다
              onDarkGround ? 'max-md:border-garden-cream' : 'max-md:border-garden-deep'
            } ${
              active === i
                ? `text-garden-deep md:translate-x-[5px] ${onDarkGround ? 'max-md:bg-garden-cream' : 'max-md:bg-garden-deep'}`
                : 'text-garden-deep/45'
            }`}
          >
            {s.nav}
          </button>
        ))}
      </nav>

      <main className="relative z-[2]">
        {STAGES.map((s, i) => (
          <section
            key={s.nav}
            ref={(el) => {
              panelRefs.current[i] = el
            }}
            className="relative h-dvh min-h-[560px] snap-start snap-always"
          >
            <motion.div
              className="absolute inset-0"
              initial="hidden"
              whileInView="show"
              viewport={{ amount: 0.45 }}
              transition={{ staggerChildren: 0.12 }}
            >
              {/* 땅 위: 소제목 + 제목. 아래 끝을 땅 경계선 40px 위에 맞춘다 */}
              <div
                ref={(el) => {
                  copyRefs.current[i] = el
                }}
                className="absolute right-[8vw] bottom-[calc(100%-var(--ground)+40px)] left-[8vw] max-w-[640px] text-garden-deep md:right-[10vw] md:left-[18vw]"
              >
                <motion.p
                  variants={reveal}
                  className="mb-[21px] flex items-center gap-[9px] font-dm-mono text-[10px] tracking-[.1em] uppercase before:h-px before:w-[27px] before:bg-current before:content-['']"
                >
                  {s.kicker}
                </motion.p>
                <motion.div
                  variants={reveal}
                  role="heading"
                  aria-level={i === 0 ? 1 : 2}
                  className={`font-display leading-[.89] font-semibold ${
                    // 모바일은 화면 폭에 맞춰 줄여 BUSINESS. 같은 긴 단어가 넘치지 않게
                    i === 0
                      ? 'text-[clamp(44px,13vw,65px)] md:text-[clamp(65px,9.3vw,150px)]'
                      : 'text-[clamp(40px,12vw,57px)] md:text-[clamp(57px,8.1vw,130px)]'
                  }`}
                >
                  {i === 0 ? (
                    <>
                      PLAN
                      <SproutT key={sproutKey} /> YOUR
                    </>
                  ) : (
                    s.lead
                  )}
                  <br />
                  {s.pre}
                  <span className={`italic ${s.accent}`}>{s.word}</span>
                </motion.div>
              </div>

              {/* 땅 아래: 본문 (+ 마지막 단계 버튼). 위 끝을 땅 경계선 32px 아래에 맞춘다.
                  마지막 단계는 땅이 짙은 숲색이라 글을 크림색으로 뒤집는다 */}
              <div
                className={`absolute top-[calc(var(--ground)+32px)] right-[8vw] left-[8vw] md:right-[10vw] md:left-[18vw] ${
                  i === STAGES.length - 1 ? 'text-garden-cream' : 'text-garden-deep'
                }`}
              >
                <motion.p
                  variants={reveal}
                  // break-keep: 한국어를 글자 단위가 아닌 단어 단위로 줄바꿈 ("시작/됩니다"처럼 단어가 쪼개지지 않게)
                  // text-pretty: 마지막 줄에 단어 하나만 외롭게 남지 않도록 줄 길이를 고르게
                  className="max-w-[335px] text-[15px] leading-[1.48] break-keep text-pretty md:text-base"
                >
                  {s.body}
                </motion.p>
                {i === STAGES.length - 1 && (
                  <motion.div variants={reveal}>
                    <MotionLink
                      to="/chat"
                      className="mt-6 inline-flex items-center gap-2 rounded-full bg-garden-cream px-6 py-3.5 font-dm-mono text-[11px] tracking-[.08em] text-garden-deep uppercase"
                      whileHover={{ scale: 1.04 }}
                      whileTap={{ scale: 0.97 }}
                      transition={{ type: 'spring', stiffness: 400, damping: 24 }}
                    >
                      분석 시작하기 →
                    </MotionLink>
                  </motion.div>
                )}
              </div>
            </motion.div>

            {i === 0 && (
              <aside className="absolute right-[6vw] bottom-[10vh] hidden w-[190px] font-dm-mono text-[11px] leading-[1.55] md:block">
                <strong className="mb-[7px] block font-medium text-garden-rose">ONE GOOD SEED</strong>
                처음엔 작아도 됩니다. 시작할 마음만 있다면.
              </aside>
            )}
            {/* 하단 문구: 데스크톱만. 왼쪽 버튼과 오른쪽 아래 'ADD A LITTLE SUN' 사이 맨 아래에 둔다 (모바일은 자리가 없어 숨김) */}
            {i === STAGES.length - 1 && (
              <div className="absolute right-[calc(4vw+180px)] bottom-5 left-[18vw] hidden justify-between border-t border-garden-cream/25 pt-3 font-dm-mono text-[10px] tracking-[.07em] text-garden-cream uppercase md:flex">
                <span>BIZU / Business garden</span>
                <span>Grow something real</span>
              </div>
            )}
          </section>
        ))}
      </main>

      <button
        type="button"
        onClick={addSun}
        className="fixed bottom-[19px] left-[7vw] z-40 cursor-pointer rounded-full border border-garden-deep/35 bg-garden-cream/70 px-[15px] py-[11px] font-dm-mono text-[10px] tracking-[.06em] text-garden-deep backdrop-blur-[6px] md:right-[4vw] md:bottom-6 md:left-auto"
      >
        ADD A LITTLE SUN
      </button>
    </div>
  )
}
