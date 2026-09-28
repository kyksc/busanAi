import { motion } from 'motion/react'
import { EASE } from '../../lib/transitions'

export default function UserMessage({ text }: { text: string }) {
  return (
    <motion.div
      className="ml-auto max-w-[80%] origin-bottom-right rounded-[18px] border border-line bg-white/10 px-4 py-2.5 text-[15px] whitespace-pre-wrap text-fg"
      initial={{ opacity: 0, y: 10, scale: 0.96 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ duration: 0.45, ease: EASE }}
    >
      {text}
    </motion.div>
  )
}
