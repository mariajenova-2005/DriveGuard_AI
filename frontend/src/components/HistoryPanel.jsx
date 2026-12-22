import { API, LOCAL } from '../lib/api'
import React, { useEffect, useState } from 'react'
import axios from 'axios'

export default function HistoryPanel({ refreshKey }) {
  const [rows, setRows] = useState([])
  useEffect(() => { axios.get('/api/sessions').then((r) => setRows(r.data)).catch(() => {}) }, [refreshKey])
  return (
    <section className="card">
      <h2>Past sessions</h2>
      {rows.length === 0 ? <p className="muted">Finished sessions appear here.</p> : (
        <div className="table-wrap">
          <table>
            <thead><tr><th>Driver</th><th>Started</th><th>Peak risk</th><th>Avg</th><th>Alerts</th><th></th></tr></thead>
            <tbody>
              {rows.slice(0, 8).map((r) => (
                <tr key={r.id}>
                  <td>{r.driver}</td>
                  <td>{new Date(r.started_at + 'Z').toLocaleString()}</td>
                  <td>{r.max_risk}</td><td>{r.avg_risk}</td><td>{r.alerts}</td>
                  <td>{!LOCAL && <a href={`${API}/api/sessions/${r.id}/export.csv`}>CSV</a>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
