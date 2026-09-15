"use client";
// 좌측 사이드바 컴포넌트입니다. 구/군 -> 행정동 드롭다운(연동), 업종 다중 선택(그룹+세부),
// "분석하기" 버튼을 담당합니다. 이 컴포넌트는 상태를 직접 갖지 않고(연동동작만 하고),
// 실제 선택값은 모두 부모(page.tsx)가 갖고 있다가 props로 내려주고, 바뀌면 콜백으로 알려줍니다.
// -> 이렇게 하면 MapView/ReportPanel도 같은 선택값을 그대로 props로 받아 쓸 수 있습니다.
import { useState } from "react";
import { DISTRICTS } from "@/data/regions";
import { CATEGORIES } from "@/data/categories";
import { CATEGORY_GROUPS } from "@/data/categoryGroups";
import { getMarkerColor } from "@/lib/markerColors";
import GroupCheckbox from "@/components/GroupCheckbox";

interface SidebarProps {
  selectedDistrictId: string | null;
  selectedDongId: string | null;
  selectedCategoryIds: string[];
  isLoading: boolean;
  onSelectDistrict: (districtId: string) => void;
  onSelectDong: (dongId: string) => void;
  onToggleCategory: (categoryId: string) => void;
  /** 그룹 체크박스 하나로 여러 업종 id를 한번에 켜거나(select=true) 끕니다(select=false). */
  onToggleCategoryGroup: (categoryIds: string[], select: boolean) => void;
  onAnalyze: () => void;
  /** true면 반경 방식 대신 지도에 다각형을 직접 그려서 분석하는 모드입니다 */
  drawMode: boolean;
  onToggleDrawMode: () => void;
}

export default function Sidebar({
  selectedDistrictId,
  selectedDongId,
  selectedCategoryIds,
  isLoading,
  onSelectDistrict,
  onSelectDong,
  onToggleCategory,
  onToggleCategoryGroup,
  onAnalyze,
  drawMode,
  onToggleDrawMode,
}: SidebarProps) {
  const selectedDistrict = DISTRICTS.find((d) => d.id === selectedDistrictId);
  const dongOptions = selectedDistrict?.dongs ?? [];
  // "업종 세부 선택"을 펼쳐서 25개 원본 업종을 하나씩 고를지 여부 (화면 표시만 담당하는 상태라
  // 부모로 올릴 필요 없이 이 컴포넌트 안에서만 관리합니다)
  const [showDetail, setShowDetail] = useState(false);

  const canAnalyze = Boolean(selectedDistrictId && selectedDongId) && !isLoading && !drawMode;

  return (
    <aside className="w-[280px] shrink-0 border-r border-neutral-200 bg-white p-4 flex flex-col gap-6 overflow-y-auto">
      <div>
        <h1 className="text-lg font-bold text-neutral-900">부산 상권 나침반</h1>
        <p className="mt-1 text-xs text-neutral-500">
          지역과 업종을 선택하고 분석하기를 눌러보세요.
        </p>
      </div>

      {/* 구/군 선택 */}
      <div className="flex flex-col gap-1.5">
        <label className="text-sm font-semibold text-neutral-700">구/군</label>
        <select
          className="w-full rounded-md border border-neutral-300 bg-white px-2 py-2 text-sm text-neutral-900 disabled:bg-neutral-100 disabled:text-neutral-400"
          value={selectedDistrictId ?? ""}
          onChange={(e) => onSelectDistrict(e.target.value)}
          disabled={drawMode}
        >
          <option value="" disabled>
            구/군을 선택하세요
          </option>
          {DISTRICTS.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </select>
      </div>

      {/* 행정동 선택: 구/군을 선택해야 활성화됨 (연동 드롭다운) */}
      <div className="flex flex-col gap-1.5">
        <label className="text-sm font-semibold text-neutral-700">행정동</label>
        <select
          className="w-full rounded-md border border-neutral-300 bg-white px-2 py-2 text-sm text-neutral-900 disabled:bg-neutral-100 disabled:text-neutral-400"
          value={selectedDongId ?? ""}
          onChange={(e) => onSelectDong(e.target.value)}
          disabled={!selectedDistrict || drawMode}
        >
          <option value="" disabled>
            {selectedDistrict ? "행정동을 선택하세요" : "먼저 구/군을 선택하세요"}
          </option>
          {dongOptions.map((dong) => (
            <option key={dong.id} value={dong.id}>
              {dong.name}
            </option>
          ))}
        </select>
      </div>

      {/* 반경 방식(구/군→행정동) 대신, 지도에 원하는 영역을 직접 그려서 분석할 수도 있습니다. */}
      <button
        type="button"
        onClick={onToggleDrawMode}
        className={`rounded-md border px-3 py-2 text-sm font-medium transition ${
          drawMode
            ? "border-blue-600 bg-blue-50 text-blue-700"
            : "border-neutral-300 text-neutral-700 hover:bg-neutral-50"
        }`}
      >
        {drawMode ? "✕ 영역 그리기 취소" : "✏️ 지도에 영역 직접 그리기"}
      </button>
      {drawMode && (
        <p className="-mt-3 text-[11px] text-neutral-400">
          지도를 클릭해서 꼭짓점을 찍고, 지도 하단의 &quot;이 영역으로 분석하기&quot;를 눌러주세요.
        </p>
      )}

      {/* 업종 카테고리: 평소엔 9개 그룹으로 간단히 고르고, 필요하면 "세부 선택"을 펼쳐서
          상가업소정보 API의 실제 업종대분류 25개를 하나씩 골라도 됩니다. 그룹/세부 둘 다
          결국 같은 selectedCategoryIds(실제 업종 코드 배열)를 공유합니다. */}
      <div className="flex flex-col gap-1.5">
        <label className="text-sm font-semibold text-neutral-700">업종 카테고리</label>
        <div className="flex flex-col gap-1.5 rounded-md border border-neutral-200 p-2.5">
          {CATEGORY_GROUPS.map((group) => (
            <GroupCheckbox
              key={group.id}
              label={group.label}
              categoryIds={group.categoryIds}
              selectedCategoryIds={selectedCategoryIds}
              onToggle={onToggleCategoryGroup}
            />
          ))}
        </div>

        <button
          type="button"
          onClick={() => setShowDetail((prev) => !prev)}
          className="self-start text-xs font-medium text-blue-600 hover:underline"
        >
          {showDetail ? "▾ 업종 세부 선택 닫기" : "▸ 업종 세부 선택 (25개 전체)"}
        </button>

        {showDetail && (
          <div className="flex max-h-64 flex-col gap-1.5 overflow-y-auto rounded-md border border-neutral-200 p-2.5">
            {CATEGORIES.map((category) => (
              <label
                key={category.id}
                className="flex items-center gap-2 text-sm text-neutral-700 cursor-pointer"
              >
                <input
                  type="checkbox"
                  checked={selectedCategoryIds.includes(category.id)}
                  onChange={() => onToggleCategory(category.id)}
                  className="h-4 w-4 rounded border-neutral-300 bg-white accent-blue-600"
                />
                <span
                  className="inline-block h-2.5 w-2.5 rounded-full"
                  style={{ backgroundColor: getMarkerColor(category.id) }}
                />
                {category.label}
              </label>
            ))}
          </div>
        )}

        <p className="text-[11px] text-neutral-400">
          아무것도 선택하지 않으면 전체 업종을 조회합니다.
        </p>
      </div>

      <button
        type="button"
        onClick={onAnalyze}
        disabled={!canAnalyze}
        className="mt-auto w-full rounded-md bg-blue-600 py-2.5 text-sm font-semibold text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-neutral-300"
      >
        {isLoading ? "분석 중..." : "분석하기"}
      </button>
    </aside>
  );
}
