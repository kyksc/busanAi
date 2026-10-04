import ChatContainer from '../components/chat/ChatContainer'

// 질문은 api/client.ts의 chat()으로 보낸다 (VITE_USE_MOCK=true면 더미 응답).
// 예측 결과는 이력(localStorage)에 저장되어 이력·비교·결과 페이지로 이어진다.
export default function ChatPage() {
  return <ChatContainer />
}
