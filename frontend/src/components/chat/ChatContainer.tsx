import { AnimatePresence } from 'motion/react'
import { useState } from 'react'
import ChatGarden, { MAX_PLANTS } from './ChatGarden'
import InputBar from './InputBar'
import MessageList, { type Message } from './MessageList'
import { MOCK_ANSWER } from './mock'

export default function ChatContainer() {
  const [messages, setMessages] = useState<Message[]>([])
  // 왼쪽 정원의 식물들. id는 그 식물을 심은 질문에 대한 답변 메시지 id
  const [plants, setPlants] = useState<{ id: string; bloom: boolean }[]>([])

  // TODO: API 연결 시 MOCK_ANSWER 대신 응답을 넣는다.
  // 응답이 늦을 수 있으므로 "T.expandAt 경과 && 데이터 도착" 둘 다 만족할 때 펼치도록 바꿀 것.
  // (식물은 T.expandAt에 꽃봉오리까지 자란 뒤 살랑이며 기다리다가, 카드가 펼쳐질 때 핀다)
  function handleSend(text: string) {
    const answerId = crypto.randomUUID()
    setMessages((prev) => [
      ...prev,
      { id: crypto.randomUUID(), role: 'user', text },
      { id: answerId, role: 'assistant', answer: MOCK_ANSWER },
    ])
    // 질문 하나에 식물 하나. 정원이 다 차면(MAX_PLANTS) 더 심지 않는다
    setPlants((prev) => (prev.length < MAX_PLANTS ? [...prev, { id: answerId, bloom: false }] : prev))
  }

  // 답변 카드가 펼쳐지면 그 질문의 식물에 꽃을 피운다 (정원이 찬 뒤의 답변은 해당 식물이 없어 무시)
  function handleReveal(id: string) {
    setPlants((prev) =>
      prev.some((p) => p.id === id && !p.bloom) ? prev.map((p) => (p.id === id ? { ...p, bloom: true } : p)) : prev,
    )
  }

  // 배경은 Layout의 GardenBackground가 깔아 준다
  return (
    <div className="relative flex h-[calc(100vh-65px)] flex-col">
      {/* 채팅 열(720px) 왼쪽 빈 공간, 입력창 바로 위 땅에 정원을 둔다. 빈 공간이 충분한 넓은 화면에서만 */}
      <div className="pointer-events-none absolute bottom-[84px] left-[max(2vw,calc(50%-360px-250px))] hidden w-[220px] xl:block">
        <AnimatePresence>{plants.length > 0 && <ChatGarden plants={plants} />}</AnimatePresence>
      </div>
      <MessageList messages={messages} onReveal={handleReveal} />
      <InputBar onSend={handleSend} />
    </div>
  )
}
