// 상가 목록(StoreItem[])을 받아서, 우측 리포트 패널에 필요한 통계로 요약하는 순수 계산 함수입니다.
// (화면 표시 로직과 계산 로직을 분리해두면, 나중에 계산 방식이 바뀌어도 컴포넌트를 건드릴 필요가 없습니다.)
import { getCategoryLabel } from "@/data/categories";
import { getMarkerColor, isPrimaryCategory, OTHER_COLOR, PRIMARY_CATEGORY_IDS } from "@/lib/markerColors";
import { AnalysisResult, StoreItem } from "@/types";

export function computeAnalysis(stores: StoreItem[]): AnalysisResult {
  const byCategory: Record<string, number> = {};

  for (const store of stores) {
    byCategory[store.categoryId] = (byCategory[store.categoryId] ?? 0) + 1;
  }

  // Top3는 25개 실제 업종 전체를 기준으로 계산합니다 (색상 제한과 무관하게, 텍스트 순위라 정확도가 중요함).
  const top3 = Object.entries(byCategory)
    .map(([categoryId, count]) => ({ categoryId, count }))
    .sort((a, b) => b.count - a.count)
    .slice(0, 3);

  return {
    totalCount: stores.length,
    byCategory,
    top3,
  };
}

/** 도넛 차트/범례처럼 "색으로" 구분해서 보여줄 항목입니다. 기타는 여러 업종을 합친 값입니다. */
export interface DisplayCategory {
  id: string;
  label: string;
  color: string;
  count: number;
}

/**
 * byCategory(25개 실제 업종별 집계)를 도넛 차트용으로 다시 묶습니다.
 * 색상 접근성 때문에 지정한 3개 주요 업종만 각자 보여주고, 나머지는 전부 "기타"로 합칩니다.
 * (마커 색상 규칙과 반드시 같은 3개를 써야 "지도 색 = 차트 색"이 일치하므로, 색은 항상
 * lib/markerColors.ts에서 가져옵니다 - 여기서 색을 따로 정하지 않습니다.)
 */
export function groupForChart(byCategory: Record<string, number>): DisplayCategory[] {
  const result: DisplayCategory[] = [];

  for (const categoryId of PRIMARY_CATEGORY_IDS) {
    const count = byCategory[categoryId] ?? 0;
    if (count > 0) {
      result.push({ id: categoryId, label: getCategoryLabel(categoryId), color: getMarkerColor(categoryId), count });
    }
  }

  const otherCount = Object.entries(byCategory)
    .filter(([categoryId]) => !isPrimaryCategory(categoryId))
    .reduce((sum, [, count]) => sum + count, 0);

  if (otherCount > 0) {
    result.push({ id: "etc", label: "기타", color: OTHER_COLOR, count: otherCount });
  }

  return result;
}
