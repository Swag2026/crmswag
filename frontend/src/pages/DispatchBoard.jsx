import { useEffect, useState, useCallback } from 'react'
import {
  DndContext, closestCenter, PointerSensor, useSensor, useSensors,
} from '@dnd-kit/core'
import {
  SortableContext, verticalListSortingStrategy, arrayMove,
} from '@dnd-kit/sortable'
import client from '../api/client'
import OrderRow from '../components/OrderRow'

function todayStr() {
  return new Date().toISOString().slice(0, 10)
}

export default function DispatchBoard() {
  const [date, setDate] = useState(todayStr())
  const [orders, setOrders] = useState([])
  const [drivers, setDrivers] = useState([])
  const [loading, setLoading] = useState(false)
  const [pulling, setPulling] = useState(false)
  const [message, setMessage] = useState('')

  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 5 } }))

  const loadOrders = useCallback(async () => {
    setLoading(true)
    try {
      const res = await client.get('/api/orders', { params: { target_date: date } })
      setOrders(res.data)
    } finally {
      setLoading(false)
    }
  }, [date])

  const loadDrivers = useCallback(async () => {
    const res = await client.get('/api/drivers')
    setDrivers(res.data.filter((d) => d.is_active))
  }, [])

  useEffect(() => { loadOrders() }, [loadOrders])
  useEffect(() => { loadDrivers() }, [loadDrivers])

  async function handlePull() {
    setPulling(true)
    setMessage('')
    try {
      const res = await client.post('/api/orders/pull', null, { params: { target_date: date } })
      setMessage(`✅ ${res.data.pulled} naye orders aaye, ${res.data.updated} update hue. Total: ${res.data.total_for_date}`)
      await loadOrders()
    } catch (err) {
      setMessage('❌ Odoo se pull nahi hua: ' + (err.response?.data?.detail || err.message))
    } finally {
      setPulling(false)
    }
  }

  function handleDragEnd(event) {
    const { active, over } = event
    if (!over || active.id === over.id) return

    setOrders((items) => {
      const oldIndex = items.findIndex((i) => i.id === active.id)
      const newIndex = items.findIndex((i) => i.id === over.id)
      const reordered = arrayMove(items, oldIndex, newIndex)

      // persist new sequence to backend
      const payload = { items: reordered.map((o, idx) => ({ id: o.id, sequence: idx + 1 })) }
      client.post('/api/orders/reorder', payload).catch(() => {})

      return reordered
    })
  }

  async function handleAssignDriver(orderId, driverId) {
    const res = await client.patch(`/api/orders/${orderId}/assign-driver`, { driver_id: driverId })
    setOrders((prev) => prev.map((o) => (o.id === orderId ? res.data : o)))
  }

  async function handleStatusChange(orderId, status) {
    const res = await client.patch(`/api/orders/${orderId}/status`, { status })
    setOrders((prev) => prev.map((o) => (o.id === orderId ? res.data : o)))
  }

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 16, marginBottom: 20, flexWrap: 'wrap' }}>
        <h2 style={{ margin: 0 }}>Dispatch Board</h2>
        <input
          type="date"
          value={date}
          onChange={(e) => setDate(e.target.value)}
          style={dateInput}
        />
        <button onClick={handlePull} disabled={pulling} style={pullBtn}>
          {pulling ? 'Pulling from Odoo...' : '⟳ Pull from Odoo'}
        </button>
        <span style={{ fontSize: 13, color: '#9a9ba5' }}>{orders.length} orders</span>
      </div>

      {message && <div style={{ marginBottom: 12, fontSize: 13, color: '#c8c9d3' }}>{message}</div>}

      {loading ? (
        <p style={{ color: '#9a9ba5' }}>Loading...</p>
      ) : orders.length === 0 ? (
        <p style={{ color: '#9a9ba5' }}>Is date ke liye koi order nahi hai. "Pull from Odoo" dabao.</p>
      ) : (
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
          <SortableContext items={orders.map((o) => o.id)} strategy={verticalListSortingStrategy}>
            {orders.map((order, idx) => (
              <OrderRow
                key={order.id}
                order={order}
                index={idx}
                drivers={drivers}
                editable
                onAssignDriver={handleAssignDriver}
                onStatusChange={handleStatusChange}
              />
            ))}
          </SortableContext>
        </DndContext>
      )}
    </div>
  )
}

const dateInput = {
  background: '#15171d', color: '#e8e8ec', border: '1px solid #2a2d36',
  borderRadius: 6, padding: '8px 10px',
}
const pullBtn = {
  background: '#5b6cff', color: 'white', border: 'none', borderRadius: 6,
  padding: '8px 16px', fontWeight: 600, cursor: 'pointer',
}
