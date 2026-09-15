"use client";
// 우측 리포트 패널 컴포넌트입니다. 지역이 선택되기 전에는 비어있는 안내만 보여주고,
// 분석 결과(analysis)가 들어오면 총 점포수/업종별 분포 도넛차트/대표 업종 Top3/거주인구 카드를 보여줍니다.
// 매출은 아직 반경 단위로 쓸만한 무료 공공데이터를 못 찾아서 "준비 중" 표시만 해뒀습니다.
import { PieChart, Pie, Cell, Tooltip, ResponsiveContainer } from "recharts";
import { getCategoryLabel } from "@/data/categories";
import { groupForChart } from "@/lib/analysis";
import { getMarkerColor } from "@/lib/markerColors";
import { AnalysisResult, PopulationInfo } from "@/types";

interface ReportPanelProps {
  /** 선택된 지역명 (예: "부산진구 부전동(서면)"). 아직 선택 전이면 null */
  regionLabel: string | null;
  analysis: AnalysisResult | null;
  population: PopulationInfo | null;
  errorMessage: string | null;
}

export default function ReportPanel({ regionLabel, analysis, population, errorMessage }: ReportPanelProps) {
  if (!regionLabel) {
    return (
      <aside className="w-[320px] shrink-0 border-l border-neutral-200 bg-white p-4">
        <p className="text-sm text-neutral-400">
          좌측에서 지역을 선택하고 분석하기를 누르면
          <br />
          이곳에 리포트가 표시됩니다.
        </p>
      </aside>
    );
  }

  return (
    <aside className="w-[320px] shrink-0 overflow-y-auto border-l border-neutral-200 bg-white p-4 flex flex-col gap-4">
      <div>
        <p className="text-xs text-neutral-400">선택 지역</p>
        <h2 className="text-lg font-bold text-neutral-900">{regionLabel}</h2>
      </div>

      {errorMessage && (
        <div className="rounded-md bg-red-50 p-3 text-sm text-red-600">{errorMessage}</div>
      )}

      {!errorMessage && !analysis && (
        <div className="rounded-md bg-neutral-50 p-3 text-sm text-neutral-500">
          분석 데이터를 불러오는 중입니다...
        </div>
      )}

      {analysis && (
        <>
          {/* 총 점포수 카드 */}
          <Card title="총 점포수">
            <p className="text-3xl font-bold text-neutral-900">
              {analysis.totalCount.toLocaleString()}
              <span className="ml-1 text-base font-normal text-neutral-500">개</span>
            </p>
          </Card>

          {/* 업종별 분포 도넛 차트: 색 구분이 가능한 3개 주요 업종 + "기타"(나머지 22개 업종 합계)로 보여줍니다.
              (지도 마커와 같은 3색 규칙을 씁니다 - 자세한 이유는 lib/markerColors.ts 주석 참고) */}
          <Card title="업종별 분포">
            {(() => {
              const chartData = groupForChart(analysis.byCategory);
              if (chartData.length === 0) {
                return <p className="text-sm text-neutral-400">표시할 데이터가 없습니다.</p>;
              }
              return (
                <>
                  <div className="h-45">
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart>
                        <Pie
                          data={chartData}
                          dataKey="count"
                          nameKey="label"
                          innerRadius={45}
                          outerRadius={70}
                          paddingAngle={2}
                        >
                          {chartData.map((c) => (
                            <Cell key={c.id} fill={c.color} />
                          ))}
                        </Pie>
                        <Tooltip />
                      </PieChart>
                    </ResponsiveContainer>
                  </div>
                  <ul className="mt-2 flex flex-col gap-1">
                    {chartData.map((c) => (
                      <li key={c.id} className="flex items-center justify-between text-sm">
                        <span className="flex items-center gap-1.5 text-neutral-600">
                          <span
                            className="inline-block h-2.5 w-2.5 rounded-full"
                            style={{ backgroundColor: c.color }}
                          />
                          {c.label}
                        </span>
                        <span className="font-medium text-neutral-800">{c.count}개</span>
                      </li>
                    ))}
                  </ul>
                  {chartData.some((c) => c.id === "etc") && (
                    <p className="mt-2 text-[11px] text-neutral-400">
                      &quot;기타&quot;는 음식·소매·수리개인을 제외한 나머지 업종(정보통신, 교육, 보건의료 등)을
                      모두 합친 값입니다. 정확한 업종은 지도 마커를 클릭하면 볼 수 있습니다.
                    </p>
                  )}
                </>
              );
            })()}
          </Card>

          {/* 대표 업종 Top3 */}
          <Card title="대표 업종 Top 3">
            {analysis.top3.length === 0 ? (
              <p className="text-sm text-neutral-400">표시할 데이터가 없습니다.</p>
            ) : (
              <ol className="flex flex-col gap-2">
                {analysis.top3.map((item, index) => (
                  <li key={item.categoryId} className="flex items-center gap-2 text-sm">
                    <span className="flex h-5 w-5 items-center justify-center rounded-full bg-neutral-100 text-xs font-semibold text-neutral-600">
                      {index + 1}
                    </span>
                    <span
                      className="inline-block h-2.5 w-2.5 rounded-full"
                      style={{ backgroundColor: getMarkerColor(item.categoryId) }}
                    />
                    <span className="text-neutral-700">{getCategoryLabel(item.categoryId)}</span>
                    <span className="ml-auto font-medium text-neutral-800">{item.count}개</span>
                  </li>
                ))}
              </ol>
            )}
          </Card>

          {/* 거주인구: 통계청 SGIS 인구총조사 기준입니다. "유동인구"(통신사 신호 기반 실시간 체류
              인구, 서울시에만 있는 데이터)와는 다른 개념이라 이름을 명확히 구분해서 표시합니다. */}
          <Card title="거주인구">
            {population ? (
              <div className="flex flex-col gap-2">
                <p className="text-2xl font-bold text-neutral-900">
                  {population.totalPopulation.toLocaleString()}
                  <span className="ml-1 text-sm font-normal text-neutral-500">명</span>
                </p>
                <div className="flex justify-between text-sm text-neutral-600">
                  <span>가구수</span>
                  <span className="font-medium text-neutral-800">
                    {population.householdCount.toLocaleString()}가구
                  </span>
                </div>
                <div className="flex justify-between text-sm text-neutral-600">
                  <span>평균 연령</span>
                  <span className="font-medium text-neutral-800">{population.averageAge.toFixed(1)}세</span>
                </div>

                {/* 연령대별 비율: 10대~60대 이상 6개 구간, 순서가 있는(ordinal) 데이터라
                    막대 색은 하나로 통일하고 위치 순서로만 구분합니다 (막대마다 색을 다르게
                    주면 오히려 "다른 종류"처럼 보여서 순서를 읽기 어려워집니다). */}
                {population.ageGroups.length > 0 && (
                  <div className="mt-1 flex flex-col gap-1.5">
                    <p className="text-xs font-semibold text-neutral-500">연령대별 비율</p>
                    {(() => {
                      const total = population.ageGroups.reduce((sum, g) => sum + g.count, 0);
                      return population.ageGroups.map((g) => {
                        const pct = total > 0 ? (g.count / total) * 100 : 0;
                        return (
                          <div key={g.label} className="flex items-center gap-2 text-xs">
                            <span className="w-16 shrink-0 text-neutral-600">{g.label}</span>
                            <div className="h-3 flex-1 overflow-hidden rounded-full bg-neutral-100">
                              <div
                                className="h-full rounded-full bg-blue-600"
                                style={{ width: `${pct}%` }}
                              />
                            </div>
                            <span className="w-9 shrink-0 text-right font-medium text-neutral-700">
                              {pct.toFixed(0)}%
                            </span>
                          </div>
                        );
                      });
                    })()}
                    <p className="text-[11px] text-neutral-400">10세 미만 인구는 제외한 비율입니다.</p>
                  </div>
                )}

                <p className="text-[11px] text-neutral-400">
                  {population.admName} · {population.year}년 인구총조사 기준 (통계청 SGIS)
                </p>
              </div>
            ) : (
              <NoDataYet reason="SGIS 인구 데이터를 불러오지 못했습니다 (키 미설정이거나 일시적 오류)." />
            )}
          </Card>

          {/* 매출: 반경 단위로 쓸만한 무료 공공 오픈API를 아직 못 찾아서 준비 중입니다. */}
          <Card title="매출 추정">
            <ComingSoon reason="반경 단위 매출 데이터를 주는 무료 공공API를 아직 찾지 못했습니다." />
          </Card>
        </>
      )}
    </aside>
  );
}

function Card({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-neutral-200 p-3">
      <h3 className="mb-2 text-sm font-semibold text-neutral-700">{title}</h3>
      {children}
    </div>
  );
}

function ComingSoon({ reason }: { reason: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-1 rounded-md bg-neutral-50 p-3 text-center">
      <p className="text-sm text-neutral-400">준비 중입니다</p>
      <p className="text-[11px] text-neutral-400">{reason}</p>
    </div>
  );
}

function NoDataYet({ reason }: { reason: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-1 rounded-md bg-neutral-50 p-3 text-center">
      <p className="text-sm text-neutral-400">정보 없음</p>
      <p className="text-[11px] text-neutral-400">{reason}</p>
    </div>
  );
}
