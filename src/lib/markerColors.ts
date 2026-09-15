// 지도 마커/차트에 쓸 "색상"을 정하는 규칙입니다. (업종 이름/목록 자체는 data/categories.ts 참고)
//
// 왜 업종 25개에 색을 다 다르게 주지 않나요?
// 지도 위 마커처럼 "아무 점이나 옆에 붙어서 보일 수 있는" 화면에서는, 색맹 시뮬레이션 기준으로
// 서로 안전하게 구분되는 색이 최대 3개 정도입니다(dataviz 색상 가이드의 validate_palette.js로
// 직접 검증함 - 8개를 다 쓰면 초록↔주황 조합이 사실상 구분이 안 되는 것으로 나옴).
// 그래서 실제로 자주 나오는 3개 업종만 고유 색을 주고, 나머지 22개 업종은 전부 "기타"라는
// 회색 하나로 묶습니다. 정확한 업종명은 색이 아니라 항상 텍스트로 같이 보여줍니다
// (마커 클릭 시 인포윈도우, 사이드바 체크박스 라벨, 대표 업종 Top3 등 - 그래서 정보 손실은 없습니다).
//
// TODO: 실제 사용해보면서 이 3개가 지역 특성상 안 맞으면(예: 관광지라 "숙박"이 훨씬 중요하면)
// PRIMARY_COLORS만 바꾸면 됩니다. 나머지 코드는 손댈 필요 없습니다.
const PRIMARY_COLORS: Record<string, string> = {
  I2: "#2a78d6", // 음식 - blue
  G2: "#eb6834", // 소매 - orange
  S2: "#1baf7a", // 수리·개인(미용실·세탁소 등 생활서비스) - aqua
};

export const OTHER_COLOR = "#898781"; // 기타 - 그 외 22개 업종 전부

export function getMarkerColor(categoryId: string): string {
  return PRIMARY_COLORS[categoryId] ?? OTHER_COLOR;
}

export function isPrimaryCategory(categoryId: string): boolean {
  return categoryId in PRIMARY_COLORS;
}

/** 리포트 패널의 도넛 차트/범례에 쓸 고정 순서 (기타는 항상 마지막) */
export const PRIMARY_CATEGORY_IDS = Object.keys(PRIMARY_COLORS);
