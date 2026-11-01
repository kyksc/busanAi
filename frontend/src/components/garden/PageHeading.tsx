import { motion } from 'motion/react'
import type { ReactNode } from 'react'
import { rise, stagger } from '../../lib/transitions'

interface Props {
  kicker: string // DM Mono 소제목 (예: '02 / Look back')
  lead: string // 제목 앞부분
  word: string // 이탤릭 강조 단어
  accent?: string // 강조 단어 색 (Tailwind 클래스)
  children?: ReactNode // 제목 아래 한국어 설명
  aside?: ReactNode // 오른쪽(모바일은 아래)에 붙는 버튼 등
}

// 홈 단계 제목과 같은 결: 선 + 소제목, Fraunces 대문자 제목, 이탤릭 강조 단어
export default function PageHeading({ kicker, lead, word, accent = 'text-garden-rose', children, aside }: Props) {
  return (
    <motion.header
      className="mb-8 flex flex-col gap-5 md:flex-row md:items-end md:justify-between"
      variants={stagger(0.1)}
      initial="hidden"
      animate="show"
    >
      <div>
        <motion.p
          variants={rise}
          className="mb-4 flex items-center gap-[9px] font-dm-mono text-[10px] tracking-[.1em] text-fg uppercase before:h-px before:w-[27px] before:bg-current before:content-['']"
        >
          {kicker}
        </motion.p>
        <motion.h1
          variants={rise}
          className="font-display text-[clamp(38px,9vw,64px)] leading-[.92] font-semibold text-fg"
        >
          {lead} <span className={`italic ${accent}`}>{word}</span>
        </motion.h1>
        {children && (
          <motion.p variants={rise} className="mt-4 max-w-[420px] text-[15px] leading-[1.5] break-keep text-pretty text-sub">
            {children}
          </motion.p>
        )}
      </div>
      {aside && <motion.div variants={rise}>{aside}</motion.div>}
    </motion.header>
  )
}
