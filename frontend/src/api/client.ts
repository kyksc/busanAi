import type { ChatRequest, ChatResponse } from '../types/api'
import { mockChat } from './mock'
import { parseChatResponse } from './validate'
import { supabase } from '../lib/supabase'

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '/api'
const USE_MOCK = import.meta.env.VITE_USE_MOCK === 'true'
const TIMEOUT_MS = 30_000 // 이 시간 안에 응답이 없으면 포기하고 오류 카드를 띄운다

/** 로그인 토큰 헤더. 백엔드가 이 토큰을 검증하고 없거나 틀리면 401로 답한다. getSession은 만료된 토큰을 알아서 갱신한다 */
async function authHeader(): Promise<Record<string, string>> {
  const { data } = (await supabase?.auth.getSession()) ?? {}
  const token = data?.session?.access_token
  return token ? { Authorization: `Bearer ${token}` } : {}
}

/** POST 요청 → JSON. 실패 이유를 사람이 읽을 수 있는 문장으로 바꿔 던진다 (채팅 오류 카드에 그대로 보인다) */
async function post(path: string, body: unknown): Promise<unknown> {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS)
  try {
    const auth = await authHeader()
    let res: Response
    try {
      res = await fetch(`${BASE_URL}${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...auth },
        body: JSON.stringify(body),
        signal: controller.signal,
      })
    } catch (err) {
      if (controller.signal.aborted) throw new Error(`응답이 ${TIMEOUT_MS / 1000}초 넘게 오지 않았어요.`, { cause: err })
      throw new Error('서버에 연결하지 못했어요. 백엔드가 켜져 있는지 확인하세요.', { cause: err })
    }
    if (res.status === 401) throw new Error('로그인이 만료됐어요. 다시 로그인해 주세요.')
    if (!res.ok) throw new Error(`${path} 요청 실패 (${res.status})`)
    try {
      return await res.json()
    } catch (err) {
      throw new Error('응답이 JSON 형식이 아니에요.', { cause: err })
    }
  } finally {
    clearTimeout(timer)
  }
}

export async function chat(req: ChatRequest): Promise<ChatResponse> {
  const raw = USE_MOCK ? await mockChat(req) : await post('/chat', req)
  try {
    return parseChatResponse(raw)
  } catch (err) {
    // 어느 필드가 틀렸는지 오류 카드에 나오고, 원본 응답은 개발자 도구 콘솔에서 볼 수 있게 남긴다
    console.error('[chat] 약속과 다른 응답:', raw)
    throw err
  }
}
