// 사이드바에서 "간단하게" 고를 수 있는 업종 그룹입니다.
// data/categories.ts의 실제 업종대분류 25개를 사람이 보기 편하게 9개 묶음으로 나눈 것입니다
// (묶는 기준: 소상공인 상권분석 관점에서 흔히 같이 보는 업종끼리). 25개를 전부 나눠 담았고
// (합쳐서 25개, 빠지거나 겹치는 항목 없음), 세부적으로 고르고 싶으면 사이드바의
// "업종 세부 선택" 펼침 영역에서 categories.ts의 25개 원본 카테고리를 직접 고를 수 있습니다.
//
// 그룹 체크박스와 세부 체크박스는 결국 같은 상태(selectedCategoryIds, 실제 업종 코드 배열)를
// 공유합니다 - 그룹 체크박스는 "이 묶음에 속한 코드들을 한번에 켜고 끄는 단축키"일 뿐입니다.
export interface CategoryGroup {
  id: string;
  label: string;
  /** 이 그룹이 켜고 끄는 실제 업종대분류 id들 (data/categories.ts 기준) */
  categoryIds: string[];
}

export const CATEGORY_GROUPS: CategoryGroup[] = [
  { id: "food", label: "음식·카페", categoryIds: ["I2"] },
  { id: "retail", label: "소매", categoryIds: ["G2"] },
  { id: "life", label: "생활서비스", categoryIds: ["S2", "Q2"] },
  { id: "health", label: "보건의료", categoryIds: ["Q1"] },
  { id: "edu", label: "교육", categoryIds: ["P1"] },
  { id: "culture", label: "문화·여가·숙박", categoryIds: ["R1", "I1"] },
  { id: "realestate", label: "부동산·임대", categoryIds: ["L1", "N1"] },
  { id: "professional", label: "전문·정보서비스", categoryIds: ["M1", "J1", "K1", "S1"] },
  {
    id: "etc",
    label: "기타",
    categoryIds: ["A1", "B1", "C1", "D1", "E1", "F1", "G1", "H1", "O1", "T1", "U1"],
  },
];
