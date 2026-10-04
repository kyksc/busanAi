import { useEffect, useRef } from 'react'
import type { PredictResponse } from '../../types/api'
import PageHeading from '../garden/PageHeading'
import AssistantMessage from './AssistantMessage'
import UserMessage from './UserMessage'

/** 답변 하나. pending 동안은 막대 + 캡션, 도착하면 카드로 펼쳐진다 */
export interface AssistantReply {
  status: 'pending' | 'done' | 'error'
  reply?: string // 챗봇의 문장 답변
  prediction?: PredictResponse // 예측 의도일 때만
  historyId?: string // 이력에 저장된 id → 결과 페이지 링크
  error?: string
}

export type Message =
  | { id: string; role: 'user'; text: string }
  | ({ id: string; role: 'assistant' } & AssistantReply)

interface Props {
  messages: Message[]
  onReveal: (id: string) => void // 답변 카드가 펼쳐질 때
}

export default function MessageList({ messages, onReveal }: Props) {
  const endRef = useRef<HTMLDivElement>(null)

  // 새 메시지(질문 + 막대)가 붙을 때 맨 아래로. 카드 펼침 후 스크롤은 AssistantMessage가 따로 한 번 한다.
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages.length])

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="mx-auto flex max-w-[720px] flex-col gap-6 px-4 py-8">
        {messages.length === 0 && (
          <div className="pt-[6vh]">
            <PageHeading kicker="01 / Ask the garden" lead="WHERE WILL IT" word="GROW?" accent="text-garden-leaf">
              동네와 업종을 알려주시면, 그 자리에서 가게가 얼마나 단단히 뿌리내릴 수 있을지 점수로 보여드려요.
            </PageHeading>
            <p className="font-dm-mono text-[11px] tracking-[.06em] text-sub">
              <span className="mr-2 text-garden-rose">TRY</span>“전포동에 카페 열면 어때?”
            </p>
          </div>
        )}
        {messages.map((m) =>
          m.role === 'user' ? (
            <UserMessage key={m.id} text={m.text} />
          ) : (
            <AssistantMessage key={m.id} reply={m} onReveal={() => onReveal(m.id)} />
          ),
        )}
        <div ref={endRef} />
      </div>
    </div>
  )
}
