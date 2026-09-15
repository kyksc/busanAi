// 프로젝트 전체에서 공통으로 쓰는 타입(데이터 모양)을 한 곳에 모아둔 파일입니다.
// 다른 파일에서는 이 파일에서 정의한 타입을 가져다 써서, 데이터 구조가 여기저기서 제각각이 되는 걸 막습니다.

/**
 * 업종 카테고리(업종대분류) 하나를 나타내는 타입입니다.
 * id/label은 상가업소정보 API의 실제 업종대분류 코드/명(indsLclsCd/indsLclsNm)을 그대로 씁니다.
 * 색상은 여기 포함하지 않습니다 - 지도 마커/차트 색은 접근성 때문에 카테고리별로 다 다르게 주지
 * 않고 별도 규칙(lib/markerColors.ts)으로 정하기 때문입니다.
 */
export interface Category {
  id: string;
  label: string;
}

/** 구/군 하나 (예: 부산진구) */
export interface District {
  id: string;
  name: string;
  dongs: Dong[];
}

/** 행정동 하나 (예: 부전동). 지도 이동/API 조회의 기준 좌표를 갖습니다. */
export interface Dong {
  id: string;
  name: string;
  /** 위도 */
  lat: number;
  /** 경도 */
  lng: number;
}

/** 상가업소정보 API(또는 목업)에서 받아오는 점포 1건 */
export interface StoreItem {
  id: string;
  /** 상호명 */
  name: string;
  /** 업종 카테고리 id (Category.id 와 매핑) */
  categoryId: string;
  /** 지번/도로명 주소 */
  address: string;
  lat: number;
  lng: number;
}

/** 지도에서 상가를 다시 조회할 때 기준이 되는 원(반경) 정보 */
export interface RadiusQuery {
  lat: number;
  lng: number;
  /** 반경 (미터 단위) */
  radiusM: number;
  /** 조회할 업종 카테고리 id 목록. 비어있으면 전체 업종으로 간주합니다. */
  categoryIds: string[];
}

/** 위경도 좌표 하나 */
export interface LatLng {
  lat: number;
  lng: number;
}

/** 사용자가 지도에 직접 그린 다각형 영역으로 상가를 조회할 때 쓰는 정보 */
export interface PolygonQuery {
  /** 다각형 꼭짓점들 (3개 이상). 마지막 점과 첫 점이 같을 필요는 없습니다 - 닫는 처리는 호출부가 합니다. */
  points: LatLng[];
  categoryIds: string[];
}

/** 우측 리포트 패널에 표시할, 계산이 끝난 분석 결과 */
export interface AnalysisResult {
  totalCount: number;
  /** 카테고리 id -> 점포 수 */
  byCategory: Record<string, number>;
  /** 점포 수 기준 상위 3개 업종 */
  top3: { categoryId: string; count: number }[];
}

/**
 * 통계청 SGIS의 "거주인구"(주민등록 인구총조사 기준) 정보입니다.
 * ⚠️ 이름에 "유동인구"가 아니라 "거주인구"를 쓴 이유: 실제 유동인구(통신사 신호 기반, 매달 갱신되는
 * 길거리 체류 인구)는 서울시가 KT와 별도 계약해서 만든 "서울 생활인구"라는 서울 전용 데이터라서
 * 부산에는 없습니다. SGIS가 전국 단위로 제공하는 건 인구총조사 기반의 "거주인구" 통계입니다.
 * 다른 개념이므로 화면에도 반드시 "거주인구"로 표시합니다.
 */
export interface PopulationInfo {
  admCode: string;
  admName: string;
  /** 기준 연도 (인구총조사는 매년 갱신되지 않을 수 있음) */
  year: number;
  totalPopulation: number;
  averageAge: number;
  householdCount: number;
  /** 10대~60대 이상, 6개 구간의 인구수 (10세 미만은 포함하지 않음) */
  ageGroups: { label: string; count: number }[];
}
