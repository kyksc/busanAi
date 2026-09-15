// 업종 카테고리(업종대분류) 목록입니다.
// 예전에는 "음식점/카페/소매업/서비스업/기타" 5개로 저희가 임의로 뭉뚱그려 놨었는데,
// 실제 상가업소정보 API가 업종대분류 목록을 조회하는 기능(largeUpjongList)을 제공해서,
// 그 API가 실제로 돌려주는 25개 업종대분류 코드/명을 그대로 가져와 썼습니다 (2026-09-04 확인).
// 그래서 사이드바에서 고를 수 있는 업종, 마커 클릭 시 보이는 업종명, Top3 업종 등이 전부
// 실제 API 기준 정확한 값입니다 (더 이상 저희가 지어낸 분류가 없습니다).
import { Category } from "@/types";

export const CATEGORIES: Category[] = [
  { id: "A1", label: "농업·임업·어업" },
  { id: "B1", label: "광업" },
  { id: "C1", label: "제조업" },
  { id: "D1", label: "전기·가스·증기 공급" },
  { id: "E1", label: "수도·하수 처리·원료 재생업" },
  { id: "F1", label: "건설업" },
  { id: "G1", label: "도매업" },
  { id: "G2", label: "소매" },
  { id: "H1", label: "운수·창고" },
  { id: "I1", label: "숙박" },
  { id: "I2", label: "음식" },
  { id: "J1", label: "정보통신" },
  { id: "K1", label: "금융·보험" },
  { id: "L1", label: "부동산" },
  { id: "M1", label: "과학·기술" },
  { id: "N1", label: "시설관리·임대" },
  { id: "O1", label: "공공 행정·국방" },
  { id: "P1", label: "교육" },
  { id: "Q1", label: "보건의료" },
  { id: "Q2", label: "복지 서비스" },
  { id: "R1", label: "예술·스포츠" },
  { id: "S1", label: "협회·단체" },
  { id: "S2", label: "수리·개인" },
  { id: "T1", label: "자가 생산활동" },
  { id: "U1", label: "국제기관" },
];

/** id로 카테고리 정보를 바로 찾기 위한 조회용 맵 */
export const CATEGORY_MAP: Record<string, Category> = Object.fromEntries(
  CATEGORIES.map((c) => [c.id, c])
);

export function getCategoryLabel(categoryId: string): string {
  return CATEGORY_MAP[categoryId]?.label ?? "미분류";
}
