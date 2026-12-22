import React from 'react'

export default function DetailPanel({ tel }) {
  const rows = Object.entries(tel?.details || {}).filter(([, v]) => v === null || typeof v !== 'object')
  return (
    <section className="card detail-card">
      <h2>Detailed information</h2>
      <div className="d-grid">
        {rows.length === 0 && <span className="muted">Waiting for data…</span>}
        {rows.map(([k, v]) => <div key={k}><span className="muted">{k.replace(/_/g, ' ')}</span><b>{typeof v === 'number' ? v.toFixed(2) : String(v ?? '–')}</b></div>)}
        <div><span className="muted">predicted (3 s)</span><b>{tel?.prediction?.predicted_score?.toFixed?.(0) ?? '–'}</b></div>
        <div><span className="muted">trend</span><b>{tel?.prediction?.trend ?? '–'}</b></div>
      </div>
    </section>
  )
}
