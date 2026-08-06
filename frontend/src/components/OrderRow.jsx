import { useSortable } from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'

const statusColors = {
  pending: '#6b7280',
  assigned: '#3b82f6',
  out_for_delivery: '#f59e0b',
  delivered: '#22c55e',
  cancelled: '#ef4444',
}

export default function OrderRow({ order, index, drivers, onAssignDriver, onStatusChange, editable }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: order.id })

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.6 : 1,
  }

  return (
    <div ref={setNodeRef} style={{ ...style, ...rowStyle }}>
      <div
        {...(editable ? { ...attributes, ...listeners } : {})}
        style={{ cursor: editable ? 'grab' : 'default', padding: '0 10px', color: '#666', fontSize: 18 }}
      >
        {editable ? '⋮⋮' : ''}
      </div>
      <div style={seqStyle}>{index + 1}</div>

      <div style={{ flex: 2, minWidth: 0 }}>
        <div style={{ fontWeight: 600 }}>{order.order_number}</div>
        <div style={{ fontSize: 13, color: '#9a9ba5', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
          {order.customer_name}
        </div>
      </div>

      <div style={{ flex: 2, fontSize: 13, color: '#c8c9d3' }}>
        {order.delivery_address || '—'}
      </div>

      <div style={{ flex: 1, fontSize: 13 }}>
        {order.customer_phone ? (
          <a href={`tel:${order.customer_phone}`} style={{ color: '#5b6cff' }}>{order.customer_phone}</a>
        ) : '—'}
      </div>

      <div style={{ width: 80, fontSize: 13, textAlign: 'center' }}>
        {order.cartons_qty ?? '—'}
      </div>

      {editable && (
        <div style={{ width: 160 }}>
          <select
            value={order.driver_id || ''}
            onChange={(e) => onAssignDriver(order.id, e.target.value || null)}
            style={selectStyle}
          >
            <option value="">-- Assign driver --</option>
            {drivers.map((d) => (
              <option key={d.id} value={d.id}>{d.full_name}</option>
            ))}
          </select>
        </div>
      )}

      {!editable && (
        <div style={{ width: 160, fontSize: 13 }}>{order.driver_name || '—'}</div>
      )}

      <div style={{ width: 150 }}>
        <select
          value={order.status}
          onChange={(e) => onStatusChange(order.id, e.target.value)}
          style={{ ...selectStyle, color: statusColors[order.status], fontWeight: 600 }}
        >
          <option value="pending">Pending</option>
          <option value="assigned">Assigned</option>
          <option value="out_for_delivery">Out for delivery</option>
          <option value="delivered">Delivered</option>
          <option value="cancelled">Cancelled</option>
        </select>
      </div>
    </div>
  )
}

const rowStyle = {
  display: 'flex',
  alignItems: 'center',
  gap: 10,
  background: '#15171d',
  border: '1px solid #23262e',
  borderRadius: 8,
  padding: '10px 14px',
  marginBottom: 8,
}

const seqStyle = {
  width: 28,
  height: 28,
  borderRadius: '50%',
  background: '#23262e',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  fontSize: 13,
  fontWeight: 700,
  flexShrink: 0,
}

const selectStyle = {
  width: '100%',
  background: '#0f1115',
  color: '#e8e8ec',
  border: '1px solid #2a2d36',
  borderRadius: 6,
  padding: '6px 8px',
  fontSize: 13,
}
