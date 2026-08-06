import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../api/AuthContext'

export default function Layout({ children }) {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  function handleLogout() {
    logout()
    navigate('/login')
  }

  return (
    <div style={{ minHeight: '100vh', background: '#0f1115', color: '#e8e8ec' }}>
      <header
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          padding: '14px 24px',
          borderBottom: '1px solid #23262e',
          background: '#15171d',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 24 }}>
          <strong style={{ fontSize: 16 }}>🚚 Route Planner</strong>
          <Link to="/" style={navLinkStyle}>Dispatch Board</Link>
          {user?.role === 'admin' && (
            <Link to="/drivers" style={navLinkStyle}>Drivers</Link>
          )}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
          <span style={{ fontSize: 13, color: '#9a9ba5' }}>
            {user?.full_name} · {user?.role}
          </span>
          <button onClick={handleLogout} style={logoutBtn}>Logout</button>
        </div>
      </header>
      <main style={{ padding: 24 }}>{children}</main>
    </div>
  )
}

const navLinkStyle = { color: '#c8c9d3', textDecoration: 'none', fontSize: 14 }
const logoutBtn = {
  background: '#23262e',
  color: '#e8e8ec',
  border: 'none',
  borderRadius: 6,
  padding: '6px 12px',
  cursor: 'pointer',
  fontSize: 13,
}
