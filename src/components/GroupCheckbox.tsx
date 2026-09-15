"use client";
// 업종 "그룹" 체크박스 하나입니다 (예: "음식·카페" 그룹 = 실제 업종 코드 ["I2"]).
// 그룹에 속한 업종 코드가 전부 선택되어 있으면 체크, 하나도 없으면 해제, 일부만 있으면
// "부분 선택"(가로줄) 표시를 해줘서 - 세부 선택에서 일부만 고른 상태도 사이드바에서 바로 보이게 합니다.
import { useEffect, useRef } from "react";

interface GroupCheckboxProps {
  label: string;
  categoryIds: string[];
  selectedCategoryIds: string[];
  onToggle: (categoryIds: string[], select: boolean) => void;
}

export default function GroupCheckbox({
  label,
  categoryIds,
  selectedCategoryIds,
  onToggle,
}: GroupCheckboxProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const selectedCount = categoryIds.filter((id) => selectedCategoryIds.includes(id)).length;
  const allSelected = selectedCount === categoryIds.length;
  const noneSelected = selectedCount === 0;

  // "부분 선택" 표시(가로줄)는 HTML 체크박스 속성으로만 가능하고 JSX props로는 못 줘서,
  // DOM에 직접 접근해서 설정합니다.
  useEffect(() => {
    if (inputRef.current) {
      inputRef.current.indeterminate = !allSelected && !noneSelected;
    }
  }, [allSelected, noneSelected]);

  return (
    <label className="flex items-center gap-2 text-sm text-neutral-700 cursor-pointer">
      <input
        ref={inputRef}
        type="checkbox"
        checked={allSelected}
        onChange={() => onToggle(categoryIds, !allSelected)}
        className="h-4 w-4 rounded border-neutral-300 bg-white accent-blue-600"
      />
      {label}
    </label>
  );
}
