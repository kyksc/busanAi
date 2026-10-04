import { useState, type FormEvent } from 'react'
import type { ChatMessage } from '../types/api'

interface Props {
  messages: ChatMessage[]
  loading: boolean
  onSend: (message: string) => void
}

export default function ChatPanel({ messages, loading, onSend }: Props) {
  const [input, setInput] = useState('')

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    const text = input.trim()
    if (!text || loading) return
    onSend(text)
    setInput('')
  }

  return (
    <section className="flex h-full flex-col rounded-xl bg-white shadow">
      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {messages.length === 0 && (
          <p className="text-sm text-gray-400">예: 전포동에 카페 열면 어때?</p>
        )}
        {messages.map((m, i) => (
          <div
            key={i}
            className={`max-w-[80%] rounded-lg px-3 py-2 text-sm whitespace-pre-wrap ${
              m.role === 'user' ? 'ml-auto bg-blue-600 text-white' : 'bg-gray-100 text-gray-800'
            }`}
          >
            {m.content}
          </div>
        ))}
        {loading && <p className="text-sm text-gray-400">분석 중…</p>}
      </div>

      <form onSubmit={handleSubmit} className="flex gap-2 border-t p-3">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="동네와 업종을 입력하세요"
          className="flex-1 rounded-lg border px-3 py-2 text-sm focus:ring-2 focus:ring-blue-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={loading}
          className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          전송
        </button>
      </form>
    </section>
  )
}
