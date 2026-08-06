import { useEffect, useState, useCallback } from 'react'
import client from '../api/client'

function todayStr() {
  return new Date().toISOString().slice(0, 10)
}

export default function DriverView() {
  const [date, setDate] = useState(todayStr())
  const [orders, setOrders] = useState([])
  const [loading, setLoading] = useState(false)

  const loadOrders = useCallback(async () => {
    setLoading(true)
    try {
      const res = await client.get('/api/orders', { params: { target_date: date } })
      setOrders(res.data)
    } finally {
      setLoading(false)
    }
  }, [date])

  useEffect(() => { loadOrders() }, [loadOrders])

  async function handleStatusChange(orderId, status) {
    const res = await client.patch(`/api/orders/${orderId}/status`, { status })
    setOrders((prev) => prev.map((o) => (o.id === orderId ? res.data : o)))
  }

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 16, marginBottom: 20 }}>
        <h2 style={{ margin: 0 }}>Meri Deliveries</h2>
        <input type="date" value={date} onChange={(e) => setDate(e.target.value)} style={dateInput} />
      </div>

      {loading ? (
        <p style={{ color: '#9a9ba5' }}>Loading...</p>
      ) : orders.length === 0 ? (
        <p style={{ color: '#9a9ba5' }}>Aaj koi order assign nahi hua.</p>
      ) : (
        orders.map((order, idx) => (
          <div key={order.id} style={cardStyle}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'start' }}>
              <div>
                <div style={{ fontSize: 12, color: '#9a9ba5' }}>Stop #{idx + 1}</div>
                <div style={{ fontWeight: 700, fontSize: 16 }}>{order.customer_name}</div>
                <div style={{ fontSize: 13, color: '#c8c9d3', marginTop: 4 }}>{order.delivery_address}</div>
                {order.customer_phone && (
                  <a href={`tel:${order.customer_phone}`} style={{ color: '#5b6cff', fontSize: 13 }}>
                    📞 {order.customer_phone}
                  </a>
                )}
                <div style={{ fontSize: 13, color: '#9a9ba5', marginTop: 4 }}>
                  Order: {order.order_number} · Qty: {order.cartons_qty ?? '—'}
                </div>
              </div>
              <select
                value={order.status}
                onChange={(e) => handleStatusChange(order.id, e.target.value)}
                style={selectStyle}
              >
                <option value="assigned">Assigned</option>
                <option value="out_for_delivery">Out for delivery</option>
                <option value="delivered">Delivered</option>
              </select>
            </div>
          </div>
        ))
      )}
    </div>
  )
}

const dateInput = {
  background: '#15171d', color: '#e8e8ec', border: '1px solid #2a2d36',
  borderRadius: 6, padding: '8px 10px',
}
const cardStyle = {
  background: '#15171d', border: '1px solid #23262e', borderRadius: 10,
  padding: 16, marginBottom: 10,
}
const selectStyle = {
  background: '#0f1115', color: '#e8e8ec', border: '1px solid #2a2d36',
  borderRadius: 6, padding: '6px 10px', fontSize: 13, height: 'fit-content',
}
