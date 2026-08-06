import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../api/AuthContext'

export default function Login() {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const { login } = useAuth()
  const navigate = useNavigate()

  async function handleSubmit(e) {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      await login(username, password)
      navigate('/')
    } catch (err) {
      setError(err.response?.data?.detail || 'Login fail ho gaya')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div style={{
      minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center',
      background: '#0f1115',
    }}>
      <form onSubmit={handleSubmit} style={{
        background: '#15171d', padding: 32, borderRadius: 12, width: 320,
        border: '1px solid #23262e',
      }}>
        <h2 style={{ color: '#e8e8ec', marginBottom: 20 }}>🚚 Route Planner</h2>
        <input
          placeholder="Username"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          style={inputStyle}
        />
        <input
          placeholder="Password"
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          style={inputStyle}
        />
        {error && <p style={{ color: '#ff6b6b', fontSize: 13 }}>{error}</p>}
        <button type="submit" disabled={loading} style={btnStyle}>
          {loading ? 'Logging in...' : 'Login'}
        </button>
      </form>
    </div>
  )
}

const inputStyle = {
  width: '100%', padding: '10px 12px', marginBottom: 12, borderRadius: 6,
  border: '1px solid #2a2d36', background: '#0f1115', color: '#e8e8ec',
  boxSizing: 'border-box',
}
const btnStyle = {
  width: '100%', padding: '10px 12px', borderRadius: 6, border: 'none',
  background: '#5b6cff', color: 'white', fontWeight: 600, cursor: 'pointer', marginTop: 8,
}
