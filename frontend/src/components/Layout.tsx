import { Link, NavLink, Outlet } from 'react-router'
import SpaceBackground from './SpaceBackground'
import wordmark from '../assets/bizu-wordmark.png'

const NAV = [
  { to: '/chat', label: '채팅' },
  { to: '/history', label: '이력' },
  { to: '/compare', label: '비교' },
]

export default function Layout() {
  return (
    <div className="flex min-h-screen flex-col text-fg">
      {/* 모든 페이지가 공유하는 고정 우주 배경. 헤더도 반투명이라 같은 배경이 이어져 보인다 */}
      <SpaceBackground />
      <header className="sticky top-0 z-20 flex items-center justify-between border-b border-line bg-bg/40 px-6 py-4 backdrop-blur-xl">
        <Link to="/" className="flex items-center gap-3">
          <img src={wordmark} alt="BIZU" className="h-7 w-auto" />
          <span className="hidden border-l border-line pl-3 text-sm text-sub sm:inline">부산 상권분석 AI</span>
        </Link>
        <nav className="flex gap-1">
          {NAV.map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              className={({ isActive }) =>
                `rounded-full px-3.5 py-1.5 text-sm font-medium transition-colors ${
                  isActive ? 'bg-white/10 text-fg' : 'text-sub hover:bg-white/5 hover:text-fg'
                }`
              }
            >
              {n.label}
            </NavLink>
          ))}
        </nav>
      </header>
      <main className="flex-1">
        <Outlet />
      </main>
    </div>
  )
}
