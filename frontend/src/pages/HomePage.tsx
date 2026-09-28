import { motion, useMotionValueEvent, useScroll } from 'motion/react'
import { useRef, useState } from 'react'
import { Link } from 'react-router'
import GardenCanvas from '../components/garden/GardenCanvas'
import { STAGE_COUNT, spawnSuns, type Sun } from '../components/garden/scenes'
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
    body: '모든 가게는 누군가 마음속에 심은 작은 씨앗에서 시작됩니다. 손에 잡히지 않아도, 이미 자랄 힘은 있어요.',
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
    body: '줄기는 방향을 만들고, 가지는 선택지를 만듭니다. 당신의 계획은 이제 자랄 모양을 찾습니다.',
    accent: 'text-garden-sky',
  },
  {
    nav: '04 FUNDING',
    kicker: '04 / Feed the dream',
    lead: 'WATER THE',
    word: 'FUTURE.',
    body: '자금과 지원은 새싹을 움직이게 하는 물입니다. 필요한 만큼의 에너지가 닿으면, 성장은 자연스러워집니다.',
    accent: 'text-garden-rose',
  },
  {
    nav: '05 OPEN',
    kicker: '05 / Let it live',
    lead: 'NOW,',
    word: 'BLOOM.',
    body: '아이디어가 한 그루의 나무가 되었습니다. 그 아래에서 새로운 손님과 이야기, 그리고 내일이 시작됩니다.',
    accent: 'text-garden-leaf',
  },
]

const reveal = {
  hidden: { opacity: 0, y: 24 },
  show: { opacity: 1, y: 0, transition: { duration: 0.8, ease: EASE } },
}

export default function HomePage() {
  const targetRef = useRef(0)
  const sunsRef = useRef<Sun[]>([])
  const panelRefs = useRef<(HTMLElement | null)[]>([])
  const [active, setActive] = useState(0)

  // 페이지 전체 스크롤 진행도(0~1) → 장면 위치(0~4)
  const { scrollYProgress } = useScroll()
  useMotionValueEvent(scrollYProgress, 'change', (v) => {
    targetRef.current = v * (STAGE_COUNT - 1)
    setActive(Math.round(targetRef.current))
  })

  const goTo = (i: number) => panelRefs.current[i]?.scrollIntoView({ behavior: 'smooth' })
  const addSun = () => sunsRef.current.push(...spawnSuns(window.innerWidth, window.innerHeight))

  return (
    <div className="overflow-x-clip bg-garden-cream font-garden text-garden-deep">
      <GardenCanvas targetRef={targetRef} sunsRef={sunsRef} />
      <div className="garden-wash pointer-events-none fixed inset-0 z-[1]" />

      {/* 홈 전용 헤더. multiply로 뒤 그림 색과 섞여 종이에 인쇄한 느낌 */}
      <header className="fixed top-0 z-30 flex w-full items-center justify-between px-[6vw] py-[19px] mix-blend-multiply md:px-[4vw] md:py-6">
        <Link to="/" className="font-display text-[22px] font-bold md:text-[25px]">
          BIZU
        </Link>
        <div className="flex items-center gap-6 font-dm-mono text-[10px] tracking-[.08em] uppercase">
          <span className="hidden lg:inline">A garden for first businesses</span>
          <nav className="flex gap-4">
            <Link to="/chat" className="hover:underline">채팅</Link>
            <Link to="/history" className="hover:underline">이력</Link>
            <Link to="/compare" className="hover:underline">비교</Link>
          </nav>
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
            className={`cursor-pointer text-left font-dm-mono tracking-[.08em] transition duration-300 max-md:size-[9px] max-md:rounded-full max-md:border max-md:border-garden-deep max-md:text-[0px] md:text-[10px] md:before:mr-[9px] md:before:inline-block md:before:size-[7px] md:before:rounded-full md:before:bg-current md:before:content-[''] ${
              active === i
                ? 'text-garden-deep max-md:bg-garden-deep md:translate-x-[5px]'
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
            className="relative flex min-h-screen items-end px-[8vw] pt-[14vh] pb-[17vh] md:items-center md:pt-[14vh] md:pr-[10vw] md:pb-[11vh] md:pl-[18vw]"
          >
            <motion.div
              className="max-w-[640px] text-garden-deep"
              initial="hidden"
              whileInView="show"
              viewport={{ amount: 0.45 }}
              transition={{ staggerChildren: 0.12 }}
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
                {s.lead}
                <br />
                {s.pre}
                <span className={`italic ${s.accent}`}>{s.word}</span>
              </motion.div>
              <motion.p variants={reveal} className="mt-6 max-w-[335px] text-[15px] leading-[1.48] md:text-base">
                {s.body}
              </motion.p>
              {i === STAGES.length - 1 && (
                <motion.div variants={reveal}>
                  <MotionLink
                    to="/chat"
                    className="mt-9 inline-flex items-center gap-2 rounded-full bg-garden-deep px-6 py-3.5 font-dm-mono text-[11px] tracking-[.08em] text-garden-cream uppercase"
                    whileHover={{ scale: 1.04 }}
                    whileTap={{ scale: 0.97 }}
                    transition={{ type: 'spring', stiffness: 400, damping: 24 }}
                  >
                    분석 시작하기 →
                  </MotionLink>
                </motion.div>
              )}
            </motion.div>

            {i === 0 && (
              <aside className="absolute right-[6vw] bottom-[10vh] hidden w-[190px] font-dm-mono text-[11px] leading-[1.55] md:block">
                <strong className="mb-[7px] block font-medium text-garden-rose">ONE GOOD SEED</strong>
                처음엔 작아도 됩니다. 시작할 마음만 있다면.
              </aside>
            )}
            {i === STAGES.length - 1 && (
              <div className="absolute right-[8vw] bottom-[7vh] left-[8vw] flex justify-between border-t border-garden-deep/20 pt-[17px] font-dm-mono text-[10px] tracking-[.07em] uppercase md:right-[7vw] md:bottom-[5vh] md:left-[18vw]">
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
