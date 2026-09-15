// 거주인구(통계청 SGIS) 정보를 가져오는 함수입니다. 상가업소정보와 달리, 이 데이터는
// 실패했을 때 가짜 숫자를 만들어 보여주지 않습니다 - 인구 통계 같은 숫자를 지어내면
// 실제처럼 오해할 수 있어서, 실패하면 그냥 "정보 없음" 상태(null)를 그대로 알려줍니다.
import { PopulationInfo } from "@/types";

export async function fetchPopulationInfo(
  center: { lat: number; lng: number }
): Promise<PopulationInfo | null> {
  try {
    const params = new URLSearchParams({ lat: String(center.lat), lng: String(center.lng) });
    const res = await fetch(`/api/sgis-population?${params.toString()}`);
    if (!res.ok) return null;

    const data = await res.json();
    if (data?.error) return null;

    return data as PopulationInfo;
  } catch (err) {
    console.warn("[populationApi] 거주인구 조회 실패:", err);
    return null;
  }
}
