import { StrictMode, type ComponentType } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router'
import './index.css'
import { AuthProvider } from './auth/AuthProvider'
import { redirectIfAuthed, requireAuth } from './auth/guards'
import Layout from './components/Layout'
import ErrorPage from './pages/ErrorPage'
import HomePage from './pages/HomePage'
import NotFoundPage from './pages/NotFoundPage'

// 홈 외의 페이지는 들어갈 때 받아온다. 특히 카카오맵을 쓰는 결과 페이지는 첫 화면에서 뺀다.
const page = (load: () => Promise<{ default: ComponentType }>) => () =>
  load().then((m) => ({ Component: m.default }))

const router = createBrowserRouter([
  {
    element: <Layout />,
    // 첫 화면에서 로그인 확인(loader)이 끝나기 전 잠깐 보일 자리
    HydrateFallback: () => null,
    children: [
      {
        // 경로 없는 묶음: 안쪽 페이지에서 오류가 나면 Layout(헤더)은 남기고 페이지 자리만 ErrorPage로 바꾼다
        errorElement: <ErrorPage />,
        children: [
          { path: '/', element: <HomePage /> },
          { path: '/login', loader: redirectIfAuthed, lazy: page(() => import('./pages/LoginPage')) },
          { path: '/auth/callback', lazy: page(() => import('./pages/AuthCallbackPage')) },
          { path: '/reset-password', lazy: page(() => import('./pages/ResetPasswordPage')) },
          {
            // 홈·로그인 외의 페이지는 로그인해야 들어갈 수 있다
            loader: requireAuth,
            children: [
              { path: '/chat', lazy: page(() => import('./pages/ChatPage')) },
              { path: '/history', lazy: page(() => import('./pages/HistoryPage')) },
              { path: '/compare', lazy: page(() => import('./pages/ComparePage')) },
              { path: '/population', lazy: page(() => import('./pages/PopulationPage')) },
              { path: '/simulator', lazy: page(() => import('./pages/SimulatorPage')) },
              { path: '/result/:id', lazy: page(() => import('./pages/ResultPage')) },
            ],
          },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
    ],
  },
])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AuthProvider>
      <RouterProvider router={router} />
    </AuthProvider>
  </StrictMode>,
)
