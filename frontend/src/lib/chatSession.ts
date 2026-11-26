import { parsePrediction } from '../api/validate'
import type { GardenPlant } from '../components/chat/ChatGarden'
import type { Message } from '../components/chat/MessageList'
import { historyOwner } from './history'

// 진행 중인 대화. 결과 페이지에 다녀오거나 새로고침해도 이어지도록 sessionStorage에 둔다.
// 탭을 닫으면 사라지고, 계정마다 키가 달라 다른 계정의 대화가 섞이지 않는다.
const key = () => `chat-session:${historyOwner() ?? 'guest'}`

const LEFT_WHILE_PENDING = '답변을 기다리는 동안 페이지를 옮겨서 이어 받지 못했어요.'

export interface ChatSession {
  messages: Message[]
  plants: GardenPlant[]
}

export function saveChatSession({ messages, plants }: ChatSession) {
  // 기다리던 답변은 페이지를 떠나면 받을 수 없으므로 실패로 남기고, 그 식물도 뺀다 (실패한 답변과 같은 처리)
  const pending = new Set(messages.filter((m) => m.role === 'assistant' && m.status === 'pending').map((m) => m.id))
  const snapshot: ChatSession = {
    messages: messages.map((m) =>
      m.role === 'assistant' && m.status === 'pending' ? { ...m, status: 'error', error: LEFT_WHILE_PENDING } : m,
    ),
    plants: plants.filter((p) => !pending.has(p.id)),
  }
  try {
    sessionStorage.setItem(key(), JSON.stringify(snapshot))
  } catch {
    // 저장 공간 부족·사생활 보호 모드 등은 무시한다. 대화는 이 화면에 있는 동안만 유지된다
  }
}

export function loadChatSession(): ChatSession {
  try {
    const raw = sessionStorage.getItem(key())
    const saved = (raw ? JSON.parse(raw) : null) as Partial<Record<keyof ChatSession, unknown>> | null
    if (!Array.isArray(saved?.messages) || !Array.isArray(saved.plants)) return { messages: [], plants: [] }
    const messages = saved.messages.flatMap(toMessage)
    const ids = new Set(messages.map((m) => m.id))
    return { messages, plants: saved.plants.flatMap((p) => toPlant(p, ids)) }
  } catch {
    return { messages: [], plants: [] }
  }
}

export function clearChatSession() {
  try {
    sessionStorage.removeItem(key())
  } catch {
    // 저장소를 못 쓰는 환경이면 지울 것도 없다
  }
}

// 예전 형식으로 저장됐거나 손상된 항목은 화면을 멈추게 하지 않도록 조용히 뺀다
function toMessage(v: unknown): Message[] {
  if (typeof v !== 'object' || v === null) return []
  const { id, role, text, status, reply, prediction, historyId, error, comparison, comparisonHistoryIds, noDataDongs } =
    v as Record<string, unknown>
  const strings = (x: unknown) => (Array.isArray(x) ? x.filter((s): s is string => typeof s === 'string') : undefined)
  if (typeof id !== 'string') return []
  if (role === 'user') return typeof text === 'string' ? [{ id, role, text }] : []
  if (role !== 'assistant' || (status !== 'done' && status !== 'error')) return []
  try {
    return [
      {
        id,
        role,
        status,
        restored: true,
        reply: typeof reply === 'string' ? reply : undefined,
        prediction: prediction === undefined ? undefined : parsePrediction(prediction),
        historyId: typeof historyId === 'string' ? historyId : undefined,
        comparison: Array.isArray(comparison) ? comparison.map((p) => parsePrediction(p)) : undefined,
        comparisonHistoryIds: strings(comparisonHistoryIds),
        noDataDongs: strings(noDataDongs),
        error: typeof error === 'string' ? error : undefined,
      },
    ]
  } catch {
    return []
  }
}

function toPlant(v: unknown, messageIds: Set<string>): GardenPlant[] {
  if (typeof v !== 'object' || v === null) return []
  const { id, bloom } = v as Record<string, unknown>
  if (typeof id !== 'string' || typeof bloom !== 'boolean' || !messageIds.has(id)) return []
  return [{ id, bloom, restored: true }]
}
