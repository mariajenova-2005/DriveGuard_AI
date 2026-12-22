import React, { useEffect, useState } from 'react'
import axios from 'axios'

const G = [
  ['thumbs_up', '👍', 'Thumbs up', 'Acknowledge warning', '1'],
  ['open_palm', '✋', 'Open palm', 'Silence alert (30 s)', '2'],
  ['wave', '👋', 'Wave', 'Emergency mode', '3'],
  ['one_finger', '☝️', 'One finger', 'More dashboard info', '4'],
  ['two_fingers', '✌️', 'Two fingers', 'Cancel / confirm', '5'],
  ['pinch', '🤏', 'Pinch', 'Toggle voice', '6'],
]
const NAMES = ['Thumb', 'Index', 'Middle', 'Ring', 'Pinky']

export default function GesturePanel({ gesture, running }) {
  const [toast, setToast] = useState(null)
  const trigger = (name) => running && axios.post(`/api/gesture/${name}`).catch(() => {})
  useEffect(() => {
    if (!gesture?.event) return
    setToast(gesture.event); const id = setTimeout(() => setToast(null), 2600); return () => clearTimeout(id)
  }, [gesture?.event?.id])
  useEffect(() => {
    const k = (e) => { const g = G.find((x) => x[4] === e.key); if (g && !/INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) trigger(g[0]) }
    addEventListener('keydown', k); return () => removeEventListener('keydown', k)
  }, [running])
  const cur = gesture?.current, tr = gesture?.tracking
  return (
    <section className="card gesture-card">
      <h2>Hand gestures <small className="muted">no touch needed</small></h2>
      {tr && (
        <div className={`g-track ${tr.ok ? (tr.hand ? 'ok' : 'wait') : 'bad'}`}>
          {!tr.ok ? <>⛔ Hand tracking is OFF: {tr.msg}</>
            : tr.hand ? <>🟢 Hand detected · fingers up: {(gesture.fingers || []).map((f, i) => f ? NAMES[i] : null).filter(Boolean).join(', ') || 'none (fist)'}{cur ? ` · seeing ${cur.replace('_', ' ')}` : ''}</>
            : <>🟡 Tracking ready, no hand in view. Show your hand ~40–60 cm from the camera, palm facing it, in good light.</>}
        </div>
      )}
      <div className="g-grid">
        {G.map(([k, ic, name, act, key]) => (
          <button key={k} className={`g-chip ${cur === k ? 'live' : ''}`} onClick={() => trigger(k)}
                  style={cur === k ? { '--p': `${(gesture.progress || 0) * 100}%` } : null} title={`Key ${key}`}>
            <span className="g-ic">{ic}</span><b>{name}</b><span>{act}</span>
          </button>
        ))}
      </div>
      <p className="muted g-hint">Hold a gesture ~0.5 s in front of the camera. Click a card or press keys 1–6 to test without a camera (needs a running session).</p>
      <div className="g-status">
        {gesture?.acknowledged && <span className="pill ok">✓ Acknowledged</span>}
        {gesture?.silenced && <span className="pill warn">🔇 Silenced {gesture.silence_left}s</span>}
        {gesture?.voice_muted && <span className="pill warn">Voice muted</span>}
        {gesture?.detail && <span className="pill">Detailed view</span>}
      </div>
      {toast && <div className="g-toast" key={toast.id}><span>{toast.icon}</span> {toast.action}</div>}
    </section>
  )
}
