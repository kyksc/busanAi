import ChatContainer from '../components/chat/ChatContainer'

// 지금은 목업 데이터로 답변 모프 애니메이션만 동작한다.
// API 연결 시 참고용으로 기존 구현(components/ChatPanel.tsx, api/client.ts의 chat())은 남겨 두었다.
export default function ChatPage() {
  return <ChatContainer />
}
