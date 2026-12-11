import CircleHome from './pages/CircleHome'
import Preferences from './pages/Preferences'
import Menu from './pages/Menu'
import Basket from './pages/Basket'
import Proposal from './pages/Proposal'
import ApproveShare from './pages/ApproveShare'
import PoolStatus from './pages/PoolStatus'
import Tracking from './pages/Tracking'
import CrossSell from './pages/CrossSell'
import Impact from './pages/Impact'

export const routes = [
  { path: '/', element: <CircleHome /> },
  { path: '/preferences', element: <Preferences /> },
  { path: '/menu/:restaurantId', element: <Menu /> },
  { path: '/basket', element: <Basket /> },
  { path: '/proposal', element: <Proposal /> },
  { path: '/approve', element: <ApproveShare /> },
  { path: '/pool', element: <PoolStatus /> },
  { path: '/tracking', element: <Tracking /> },
  { path: '/crosssell', element: <CrossSell /> },
  { path: '/impact', element: <Impact /> },
]
