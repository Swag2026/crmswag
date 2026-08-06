import { Routes, Route, Navigate } from 'react-router-dom'
import { useAuth } from './api/AuthContext'
import Login from './pages/Login'
import DispatchBoard from './pages/DispatchBoard'
import DriverView from './pages/DriverView'
import Drivers from './pages/Drivers'
import Layout from './components/Layout'

function ProtectedRoute({ children, roles }) {
  const { user } = useAuth()
  if (!user) return <Navigate to="/login" replace />
  if (roles && !roles.includes(user.role)) return <Navigate to="/" replace />
  return children
}

export default function App() {
  const { user } = useAuth()

  return (
    <Routes>
      <Route path="/login" element={<Login />} />

      <Route
        path="/"
        element={
          <ProtectedRoute>
            <Layout>
              {user?.role === 'driver' ? <DriverView /> : <DispatchBoard />}
            </Layout>
          </ProtectedRoute>
        }
      />

      <Route
        path="/drivers"
        element={
          <ProtectedRoute roles={['admin']}>
            <Layout>
              <Drivers />
            </Layout>
          </ProtectedRoute>
        }
      />

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
