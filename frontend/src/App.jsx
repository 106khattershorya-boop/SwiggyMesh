import { HashRouter, Navigate, Route, Routes } from 'react-router-dom'
import { CircleProvider } from './hooks/useCircle'
import { routes } from './routes'

export default function App() {
  return (
    <CircleProvider>
      <HashRouter>
        <Routes>
          {routes.map((r) => <Route key={r.path} path={r.path} element={r.element} />)}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </HashRouter>
    </CircleProvider>
  )
}
