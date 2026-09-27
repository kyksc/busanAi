import { Link } from 'react-router'
import wordmark from '../assets/bizu-wordmark.png'

export default function HomePage() {
  return (
    <div className="mx-auto flex min-h-[calc(100vh-65px)] max-w-4xl items-center justify-center px-4 py-20">
      <section className="text-center">
        <h1>
          <img src={wordmark} alt="BIZU" className="mx-auto h-24 w-auto md:h-32" />
        </h1>
        <p className="mt-3 text-[15px] tracking-wide text-sub">Your Dream, Our Support</p>
        <Link
          to="/chat"
          className="mt-12 inline-block rounded-full bg-fg px-7 py-3 font-medium text-bg transition-opacity hover:opacity-90"
        >
          분석 시작하기
        </Link>
      </section>
    </div>
  )
}
