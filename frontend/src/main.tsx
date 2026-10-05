import { StrictMode, type ComponentType } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router'
import './index.css'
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
    children: [
      {
        // 경로 없는 묶음: 안쪽 페이지에서 오류가 나면 Layout(헤더)은 남기고 페이지 자리만 ErrorPage로 바꾼다
        errorElement: <ErrorPage />,
        children: [
          { path: '/', element: <HomePage /> },
          { path: '/chat', lazy: page(() => import('./pages/ChatPage')) },
          { path: '/history', lazy: page(() => import('./pages/HistoryPage')) },
          { path: '/compare', lazy: page(() => import('./pages/ComparePage')) },
          { path: '/result/:id', lazy: page(() => import('./pages/ResultPage')) },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
    ],
  },
])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
)
