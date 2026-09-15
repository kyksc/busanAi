// 첫 화면(소개/랜딩 페이지)입니다. 서울시 상권분석 서비스처럼 "홈 화면 -> 분석 도구로 이동" 구조를
// 참고했지만, 디자인/문구/브랜딩은 새로 만들었고 그대로 베끼지 않았습니다.
// - 서울시 홈 화면에 있던 "서울시 상권현황"(전체 점포수/매출액/유동인구 실시간 통계)은 넣지 않았습니다.
//   저희는 아직 그 데이터(공공데이터 API 연동)를 갖고 있지 않아서, 숫자를 지어내는 대신 아예 빼는 쪽을
//   택했습니다 - 매출/유동인구 연동은 2단계 예정입니다.
// - 서버 컴포넌트로 충분해서(버튼 클릭 = 페이지 이동뿐) "use client"가 필요 없습니다.
import Link from "next/link";

export default function LandingPage() {
  return (
    <div className="flex min-h-screen flex-col bg-white">
      {/* 상단바 */}
      <header className="flex h-14 shrink-0 items-center justify-between border-b border-neutral-200 px-6">
        <span className="text-sm font-bold text-neutral-900">🧭 부산 상권 나침반</span>
        <nav className="flex items-center gap-4">
          <Link href="/trending" className="text-xs font-medium text-neutral-600 hover:text-blue-600">
            뜨는 상권
          </Link>
          <Link
            href="/analyze"
            className="rounded-md bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700"
          >
            분석 시작하기
          </Link>
        </nav>
      </header>

      {/* 히어로 */}
      <section className="flex flex-col items-center gap-4 bg-linear-to-b from-blue-50 to-white px-6 py-20 text-center">
        <p className="text-sm font-semibold text-blue-600">부산 예비 창업자를 위한 상권 분석</p>
        <h1 className="text-4xl font-bold leading-tight text-neutral-900">
          지도 한 장으로 보는
          <br />
          우리 동네 상권
        </h1>
        <p className="max-w-md text-sm text-neutral-500">
          구/군과 업종을 고르면, 그 주변 상가 분포와 밀집도를 지도와 리포트로 바로 보여드려요.
          공공데이터(소상공인시장진흥공단 상가업소정보) 기반입니다.
        </p>
        <Link
          href="/analyze"
          className="mt-2 rounded-md bg-blue-600 px-6 py-3 text-sm font-semibold text-white hover:bg-blue-700"
        >
          상권 분석 시작하기 →
        </Link>
      </section>

      {/* 이용 방법 3단계 */}
      <section className="mx-auto flex w-full max-w-4xl flex-col gap-6 px-6 py-16">
        <h2 className="text-center text-xl font-bold text-neutral-900">이렇게 사용해요</h2>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <StepCard
            step="1"
            title="지역 선택"
            description="부산 16개 구·군 전체와 행정동까지 골라 원하는 상권을 지정하세요."
          />
          <StepCard
            step="2"
            title="업종 필터"
            description="음식·소매·수리개인 등 실제 업종 데이터를 기준으로 원하는 업종만 골라보세요."
          />
          <StepCard
            step="3"
            title="리포트 확인"
            description="총 점포수, 업종별 분포, 대표 업종 Top3를 지도와 함께 바로 확인하세요."
          />
        </div>
      </section>

      {/* 안내 문구 */}
      <footer className="border-t border-neutral-200 px-6 py-6 text-center text-xs text-neutral-400">
        이 서비스가 보여주는 상권 정보는 공공데이터를 바탕으로 한 참고 자료이며, 실제 현황과 차이가
        있을 수 있습니다.
      </footer>
    </div>
  );
}

function StepCard({ step, title, description }: { step: string; title: string; description: string }) {
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-neutral-200 p-5">
      <span className="flex h-8 w-8 items-center justify-center rounded-full bg-blue-600 text-sm font-bold text-white">
        {step}
      </span>
      <h3 className="font-semibold text-neutral-900">{title}</h3>
      <p className="text-sm text-neutral-500">{description}</p>
    </div>
  );
}
