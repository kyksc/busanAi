import { motion } from 'motion/react'
import { useState, type FormEvent } from 'react'

export default function InputBar({ onSend }: { onSend: (text: string) => void }) {
  const [input, setInput] = useState('')

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    const text = input.trim()
    if (!text) return
    onSend(text)
    setInput('')
  }

  return (
    <form onSubmit={handleSubmit} className="border-t border-line bg-bg/40 backdrop-blur-xl">
      <div className="mx-auto flex max-w-[720px] gap-2 px-4 py-3">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="동네와 업종을 입력하세요"
          className="flex-1 rounded-full border border-line bg-surface px-4 py-2.5 text-[15px] text-fg placeholder:text-sub focus:border-sub focus:outline-none"
        />
        <motion.button
          type="submit"
          disabled={!input.trim()}
          className="rounded-full bg-fg px-5 py-2.5 text-[15px] font-medium text-bg disabled:opacity-30"
          whileTap={input.trim() ? { scale: 0.94 } : undefined}
          transition={{ type: 'spring', stiffness: 500, damping: 26 }}
        >
          전송
        </motion.button>
      </div>
    </form>
  )
}
