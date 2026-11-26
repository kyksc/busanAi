import { AnimatePresence } from 'motion/react'
import { useEffect, useState } from 'react'
import { chat } from '../../api/client'
import { loadChatSession, saveChatSession } from '../../lib/chatSession'
import { addHistory } from '../../lib/history'
import type { ChatMessage } from '../../types/api'
import ChatGarden, { MAX_PLANTS, type GardenPlant } from './ChatGarden'
import InputBar from './InputBar'
import MessageList, { type AssistantReply, type Message } from './MessageList'

const HISTORY_TURNS = 3 // 백엔드에 함께 보내는 최근 대화 턴 수 (PRD F3)

/** 화면의 메시지들 → API에 보내는 대화 이력 (최근 HISTORY_TURNS턴, 실패·대기 중 답변은 뺀다) */
function toHistory(messages: Message[]): ChatMessage[] {
  const turns: ChatMessage[] = []
  for (const m of messages) {
    if (m.role === 'user') turns.push({ role: 'user', content: m.text })
    else if (m.status === 'done' && m.reply) turns.push({ role: 'assistant', content: m.reply })
  }
  return turns.slice(-HISTORY_TURNS * 2)
}

export default function ChatContainer() {
  // 결과 페이지에 다녀와도 이어지도록 저장해 둔 대화에서 시작한다
  const [saved] = useState(loadChatSession)
  const [messages, setMessages] = useState<Message[]>(saved.messages)
  // 왼쪽 정원의 식물들. id는 그 식물을 심은 질문에 대한 답변 메시지 id
  const [plants, setPlants] = useState<GardenPlant[]>(saved.plants)

  useEffect(() => saveChatSession({ messages, plants }), [messages, plants])

  const updateReply = (id: string, patch: AssistantReply) =>
    setMessages((prev) => prev.map((m) => (m.id === id ? { ...m, ...patch } : m)))

  // 질문 → 막대(대기) → 응답 도착 → 예측이면 이력에 저장 → 카드로 펼침 (+ 결과 페이지 링크)
  // VITE_USE_MOCK=true면 chat()이 api/mock.ts의 더미 응답을 돌려준다
  async function handleSend(text: string) {
    const answerId = crypto.randomUUID()
    const history = toHistory(messages)
    setMessages((prev) => [
      ...prev,
      { id: crypto.randomUUID(), role: 'user', text },
      { id: answerId, role: 'assistant', status: 'pending' },
    ])
    // 질문 하나에 식물 하나. 정원이 다 차면(MAX_PLANTS) 더 심지 않는다
    setPlants((prev) => (prev.length < MAX_PLANTS ? [...prev, { id: answerId, bloom: false }] : prev))

    try {
      const res = await chat({ message: text, history })
      const saved = res.prediction ? addHistory(text, res.prediction) : undefined
      // 여러 동이면 동마다 이력에 저장해 각 카드에서 결과 페이지로 갈 수 있게 한다
      const comparisonHistoryIds = res.comparison?.map((p) => addHistory(text, p).id)
      updateReply(answerId, {
        status: 'done',
        reply: res.reply,
        prediction: res.prediction,
        historyId: saved?.id,
        comparison: res.comparison,
        comparisonHistoryIds,
        noDataDongs: res.noDataDongs,
      })
    } catch (err) {
      updateReply(answerId, { status: 'error', error: err instanceof Error ? err.message : undefined })
      // 답을 못 받은 질문의 식물은 꽃을 피우지 못하고 사라진다
      setPlants((prev) => prev.filter((p) => p.id !== answerId))
    }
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
