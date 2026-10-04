import type { ChatRequest, ChatResponse } from '../types/api'
import { mockChat } from './mock'

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '/api'
const USE_MOCK = import.meta.env.VITE_USE_MOCK === 'true'

async function post<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.ok) {
    throw new Error(`${path} 요청 실패 (${res.status})`)
  }
  return res.json() as Promise<T>
}

export function chat(req: ChatRequest): Promise<ChatResponse> {
  return USE_MOCK ? mockChat(req) : post<ChatResponse>('/chat', req)
}
