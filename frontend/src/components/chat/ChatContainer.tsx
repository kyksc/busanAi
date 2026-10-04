import { useState } from 'react'
import InputBar from './InputBar'
import MessageList, { type Message } from './MessageList'
import { MOCK_ANSWER } from './mock'

export default function ChatContainer() {
  const [messages, setMessages] = useState<Message[]>([])

  // TODO: API 연결 시 MOCK_ANSWER 대신 응답을 넣는다.
  // 응답이 늦을 수 있으므로 "T.expandAt 경과 && 데이터 도착" 둘 다 만족할 때 펼치도록 바꿀 것.
  function handleSend(text: string) {
    setMessages((prev) => [
      ...prev,
      { id: crypto.randomUUID(), role: 'user', text },
      { id: crypto.randomUUID(), role: 'assistant', answer: MOCK_ANSWER },
    ])
  }

  // 배경은 Layout의 SpaceBackground가 깔아 준다
  return (
    <div className="flex h-[calc(100vh-65px)] flex-col">
      <MessageList messages={messages} />
      <InputBar onSend={handleSend} />
    </div>
  )
}
