import { useEffect, useState, useCallback } from 'react'
import client from '../api/client'

export default function Drivers() {
  const [drivers, setDrivers] = useState([])
  const [form, setForm] = useState({ username: '', password: '', full_name: '', phone: '' })
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    const res = await client.get('/api/drivers')
    setDrivers(res.data)
  }, [])

  useEffect(() => { load() }, [load])

  async function handleCreate(e) {
    e.preventDefault()
    setError('')
    try {
      await client.post('/api/drivers', form)
      setForm({ username: '', password: '', full_name: '', phone: '' })
      load()
    } catch (err) {
      setError(err.response?.data?.detail || 'Driver create nahi hua')
    }
  }

  async function toggleActive(driver) {
    await client.patch(`/api/drivers/${driver.id}`, { is_active: !driver.is_active })
    load()
  }

  return (
    <div style={{ display: 'flex', gap: 32, flexWrap: 'wrap' }}>
      <div style={{ flex: 1, minWidth: 320 }}>
        <h2>Drivers</h2>
        {drivers.map((d) => (
          <div key={d.id} style={rowStyle}>
            <div>
              <div style={{ fontWeight: 600 }}>{d.full_name}</div>
              <div style={{ fontSize: 12, color: '#9a9ba5' }}>@{d.username} {d.phone ? `· ${d.phone}` : ''}</div>
            </div>
            <button onClick={() => toggleActive(d)} style={{ ...toggleBtn, background: d.is_active ? '#22c55e33' : '#ef444433', color: d.is_active ? '#22c55e' : '#ef4444' }}>
              {d.is_active ? 'Active' : 'Inactive'}
            </button>
          </div>
        ))}
      </div>

      <div style={{ width: 320 }}>
        <h2>Naya Driver Add Karo</h2>
        <form onSubmit={handleCreate}>
          <input placeholder="Full name" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} style={inputStyle} required />
          <input placeholder="Phone" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} style={inputStyle} />
          <input placeholder="Username (login)" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} style={inputStyle} required />
          <input placeholder="Password" type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} style={inputStyle} required />
          {error && <p style={{ color: '#ff6b6b', fontSize: 13 }}>{error}</p>}
          <button type="submit" style={submitBtn}>Add Driver</button>
        </form>
      </div>
    </div>
  )
}

const rowStyle = {
  display: 'flex', justifyContent: 'space-between', alignItems: 'center',
  background: '#15171d', border: '1px solid #23262e', borderRadius: 8,
  padding: '10px 14px', marginBottom: 8,
}
const toggleBtn = { border: 'none', borderRadius: 6, padding: '6px 12px', fontSize: 12, cursor: 'pointer' }
const inputStyle = {
  width: '100%', padding: '10px 12px', marginBottom: 10, borderRadius: 6,
  border: '1px solid #2a2d36', background: '#15171d', color: '#e8e8ec', boxSizing: 'border-box',
}
const submitBtn = {
  width: '100%', padding: '10px 12px', borderRadius: 6, border: 'none',
  background: '#5b6cff', color: 'white', fontWeight: 600, cursor: 'pointer',
}
