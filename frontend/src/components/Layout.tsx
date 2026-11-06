import { AnimatePresence, MotionConfig, motion } from 'motion/react'
import { Link, NavLink, useLocation, useNavigate, useOutlet } from 'react-router'
import { useAuth } from '../auth/auth'
import { EASE } from '../lib/transitions'
import GardenBackground from './GardenBackground'

const NAV = [
  { to: '/chat', label: '채팅' },
  { to: '/history', label: '이력' },
  { to: '/compare', label: '비교' },
  { to: '/population', label: '유동인구' },
  { to: '/simulator', label: '조건 분석' },
]

// 헤더 오른쪽 계정 표시: 로그인했으면 이메일 + 로그아웃, 아니면 로그인 링크
export function AccountMenu() {
  const { user, signOut } = useAuth()
  const navigate = useNavigate()
  const { pathname } = useLocation()

  if (!user) {
    if (pathname === '/login') return null
    return (
      <Link to="/login" className="font-dm-mono text-[11px] tracking-[.06em] text-sub uppercase hover:text-fg">
        로그인
      </Link>
    )
  }

  async function handleSignOut() {
    try {
      await signOut()
    } finally {
      navigate('/', { replace: true })
    }
  }

  return (
    <div className="flex items-center gap-3">
      <span className="hidden max-w-[180px] truncate font-dm-mono text-[10px] tracking-[.04em] text-sub md:inline" title={user.email}>
        {user.email}
      </span>
      <button
        type="button"
        onClick={handleSignOut}
        className="rounded-full border border-line px-3 py-1.5 font-dm-mono text-[11px] tracking-[.06em] text-sub uppercase transition-colors hover:border-garden-deep/40 hover:text-fg"
      >
        로그아웃
      </button>
    </div>
  )
}

export default function Layout() {
  const location = useLocation()
  // AnimatePresence가 나가는 페이지를 잠시 붙잡고 있을 수 있도록 Outlet 대신 요소를 고정해 둔다
  const outlet = useOutlet()
  // 홈은 자체 캔버스 배경과 헤더를 쓰므로 공통 헤더·정원 배경을 숨긴다
  const isHome = location.pathname === '/'

  return (
    // reducedMotion="user": OS에서 '동작 줄이기'를 켜면 이동·크기 애니메이션은 끄고 투명도만 남긴다
    <MotionConfig reducedMotion="user">
      <div className="flex min-h-screen flex-col font-garden text-fg">
        {/* 모든 서브 페이지가 공유하는 고정 정원 배경. 헤더도 반투명이라 같은 종이가 이어져 보인다 */}
        {!isHome && <GardenBackground />}
        {!isHome && (
          // 높이 65px 고정: 채팅 화면이 calc(100vh - 65px)로 나머지를 채운다
          <header className="sticky top-0 z-20 flex h-[65px] items-center justify-between border-b border-line bg-garden-cream/70 px-[6vw] backdrop-blur-xl md:px-[4vw]">
            {/* 홈 헤더와 같은 브랜드 표기 */}
            <Link to="/" aria-label="BIZU 홈" className="flex flex-col leading-none">
              <span className="font-display text-[22px] font-bold">BIZU</span>
              <span className="mt-1.5 font-dm-mono text-[8px] tracking-[.16em] uppercase opacity-70">BIS + YOU</span>
            </Link>
            <div className="flex items-center gap-6">
              <span className="hidden font-dm-mono text-[10px] tracking-[.08em] text-sub uppercase lg:inline">
                Busan business garden
              </span>
              <nav className="flex gap-1">
                {NAV.map((n) => (
                  <NavLink
                    key={n.to}
                    to={n.to}
                    className={({ isActive }) =>
                      `relative isolate rounded-full px-3.5 py-1.5 font-dm-mono text-[12px] tracking-[.06em] transition-colors ${
                        isActive ? 'text-garden-cream' : 'text-sub hover:text-fg'
                      }`
                    }
                  >
                    {({ isActive }) => (
                      <>
                        {/* 선택 표시 캡슐: layoutId가 같아서 메뉴 사이를 미끄러지듯 이동한다 */}
                        {isActive && (
                          <motion.span
                            layoutId="nav-pill"
                            className="absolute inset-0 -z-10 rounded-full bg-garden-deep"
                            transition={{ type: 'spring', stiffness: 420, damping: 36 }}
                          />
                        )}
                        {n.label}
                      </>
                    )}
                  </NavLink>
                ))}
              </nav>
              <AccountMenu />
            </div>
          </header>
        )}
        <main className="flex-1">
          <AnimatePresence mode="wait" initial={false}>
            <motion.div
              key={location.pathname}
              // 홈은 fixed 요소(캔버스·헤더)가 많아 transform이 걸리면 위치가 틀어지므로 투명도만 바꾼다
              initial={{ opacity: 0, y: isHome ? 0 : 8 }}
              animate={{ opacity: 1, y: 0, transition: { duration: 0.4, ease: EASE } }}
              exit={{ opacity: 0, y: isHome ? 0 : -4, transition: { duration: 0.18, ease: 'easeIn' } }}
            >
              {outlet}
            </motion.div>
          </AnimatePresence>
        </main>
      </div>
    </MotionConfig>
  )
}
