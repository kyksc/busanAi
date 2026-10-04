import { useEffect, useRef } from 'react'
import AssistantMessage from './AssistantMessage'
import type { Answer } from './mock'
import UserMessage from './UserMessage'

export type Message =
  | { id: string; role: 'user'; text: string }
  | { id: string; role: 'assistant'; answer: Answer }

export default function MessageList({ messages }: { messages: Message[] }) {
  const endRef = useRef<HTMLDivElement>(null)

  // 새 메시지(질문 + 막대)가 붙을 때 맨 아래로. 카드 펼침 후 스크롤은 AssistantMessage가 따로 한 번 한다.
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages.length])

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="mx-auto flex max-w-[720px] flex-col gap-6 px-4 py-8">
        {messages.length === 0 && (
          <p className="text-center text-[15px] text-sub">예: 전포동에 카페 열면 어때?</p>
        )}
        {messages.map((m) =>
          m.role === 'user' ? (
            <UserMessage key={m.id} text={m.text} />
          ) : (
            <AssistantMessage key={m.id} answer={m.answer} />
          ),
        )}
        <div ref={endRef} />
      </div>
    </div>
  )
}
