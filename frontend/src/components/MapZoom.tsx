import type { RefObject } from 'react'
import type { KakaoMap } from '../lib/kakaoMaps'

// 확대·축소: 카카오 기본 컨트롤은 가장자리에 붙어 흐려지므로 안쪽에 직접 둔다
export default function MapZoom({ mapRef }: { mapRef: RefObject<KakaoMap | null> }) {
  return (
    <div className="absolute top-7 right-7 z-10 flex flex-col overflow-hidden rounded-full border border-line bg-garden-cream/90 shadow-[0_8px_24px_-12px_rgba(14,52,41,.35)] backdrop-blur-md">
      {[
        { label: '확대', text: '+', delta: -1 },
        { label: '축소', text: '−', delta: 1 },
      ].map((b) => (
        <button
          key={b.label}
          type="button"
          aria-label={`지도 ${b.label}`}
          onClick={() => {
            const map = mapRef.current
            if (map) map.setLevel(map.getLevel() + b.delta, { animate: true })
          }}
          className="size-9 font-dm-mono text-[16px] leading-none text-fg transition-colors first:border-b first:border-line hover:bg-garden-deep hover:text-garden-cream"
        >
          {b.text}
        </button>
      ))}
    </div>
  )
}
