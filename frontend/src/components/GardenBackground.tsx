import GardenAmbient from './GardenAmbient'

// 서브 페이지 공통 배경: 크림 종이 + 옅은 햇살 + 가끔 지나가는 새·꽃잎 + 낮은 언덕 + 홈과 같은 종이 질감
export default function GardenBackground() {
  return (
    <div className="paper" aria-hidden>
      <div className="paper__sun" />
      {/* 언덕보다 먼저 그려서 떨어진 꽃잎이 언덕 뒤로 내려앉는다 */}
      <GardenAmbient />
      <div className="paper__hill paper__hill--back" />
      <div className="paper__hill paper__hill--front" />
      <div className="garden-wash absolute inset-0" />
    </div>
  )
}
