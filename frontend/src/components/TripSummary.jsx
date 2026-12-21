import React from 'react'
import { BADGES } from '../hooks/useDriveStats'

const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
const grade = (s) => (s >= 90 ? 'A' : s >= 75 ? 'B' : s >= 60 ? 'C' : s >= 40 ? 'D' : 'F')

export default function TripSummary({ s, user, onClose }) {
  if (!s) return null
  const rows = [['Drive time', mmss(s.driveS)], ['Average risk', s.avg.toFixed(0)], ['Peak risk', s.peak.toFixed(0)], ['Critical events', s.counts.critical],
    ['Drowsiness events', s.counts.drowsiness], ['Distraction events', s.counts.distraction], ['Phone use', s.counts.phone], ['Lane deviations', s.counts.lane],
    ['Best attentive streak', mmss(s.bestStreak)], ['Fatigue at end', `${Math.round(s.fatigue)} / 100`]]
  const download = () => {
    const html = `<!doctype html><meta charset="utf-8"><title>DriveGuard trip report</title><body style="font-family:Arial;max-width:560px;margin:30px auto"><h1>DriveGuard AI trip report</h1>
<p>${user?.full_name || 'Driver'} ${user?.vehicle_number ? '· ' + user.vehicle_number : ''}<br>${s.at.toLocaleString()}</p><h2>Safety score ${Math.round(s.score)} (grade ${grade(s.score)})</h2>
<table border="1" cellpadding="6" style="border-collapse:collapse;width:100%">${rows.map((r) => `<tr><td>${r[0]}</td><td><b>${r[1]}</b></td></tr>`).join('')}</table>
<p>Badges earned: ${s.earned.map((e) => BADGES.find((b) => b[0] === e)[2]).join(', ') || 'none'}</p><p><small>Prototype driver-monitoring report; not a certified safety record.</small></p>`
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([html], { type: 'text/html' }))
    a.download = `driveguard-trip-${Date.now()}.html`; a.click()
  }
  return (
    <div className="modal" onClick={onClose}>
      <div className="modal-box card trip" onClick={(e) => e.stopPropagation()}>
        <h2>🏁 Trip summary</h2>
        <div className="trip-score"><span>{Math.round(s.score)}</span><em>Grade {grade(s.score)}</em></div>
        <div className="trip-grid">{rows.map(([k, v]) => <div key={k}><span className="muted">{k}</span><b>{v}</b></div>)}</div>
        <div className="trip-badges">{s.earned.length ? s.earned.map((e) => { const b = BADGES.find((q) => q[0] === e); return <span key={e} className="pill ok">{b[1]} {b[2]}</span> }) : <span className="muted">No badges this trip — keep driving safely!</span>}</div>
        <div className="row"><button onClick={download}>⬇ Download report</button><button className="ghost" onClick={onClose}>Close</button></div>
      </div>
    </div>
  )
}
