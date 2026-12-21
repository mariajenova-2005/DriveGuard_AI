import React, { useEffect, useRef, useState } from 'react'
import { speak } from '../hooks/useVoice'

// "Are you awake?" test: if drowsiness stays high, ask a quick sum. Correct = fine. Wrong / no answer = loud alarm.
export default function AlertnessChallenge({ tel, running, voice, onEscalate }) {
  const [q, setQ] = useState(null), [ok, setOk] = useState(false)
  const high = useRef(0), cool = useRef(0), qRef = useRef(null)
  qRef.current = q

  useEffect(() => {
    if (!running || !tel || qRef.current) return
    const d = tel.signals?.drowsiness ?? 0, now = Date.now()
    if (d >= 0.6) {
      high.current = high.current || now
      if (now - high.current > 2500 && now > cool.current) {
        const a = 6 + Math.floor(Math.random() * 14), b = 3 + Math.floor(Math.random() * 7), ans = a + b
        const opts = [...new Set([ans, ans + 10, ans - 2, ans + 3])].sort(() => Math.random() - 0.5)
        setQ({ a, b, ans, opts, left: 12 })
        if (voice) speak(`Are you awake? Solve: ${a} plus ${b}.`, true)
      }
    } else high.current = 0
  }, [tel])

  useEffect(() => {
    if (!q) return
    const id = setInterval(() => setQ((c) => (c ? { ...c, left: c.left - 1 } : c)), 1000)
    return () => clearInterval(id)
  }, [!!q])

  const fail = () => { setQ(null); high.current = 0; cool.current = Date.now() + 30000; onEscalate() }
  useEffect(() => { if (q && q.left <= 0) fail() }, [q?.left])
  const pick = (v) => {
    if (v === q.ans) { setQ(null); high.current = 0; cool.current = Date.now() + 60000; setOk(true); setTimeout(() => setOk(false), 2500); if (voice) speak('Good. You are responsive. Please stay alert.') }
    else fail()
  }
  if (ok) return <div className="ag-result good">✅ Responsive – stay alert!</div>
  if (!q) return null
  return (
    <div className="modal wake">
      <div className="modal-box card trip">
        <h2>😴 Are you awake?</h2>
        <div className="wake-q">{q.a} + {q.b} = ?</div>
        <div className="wake-opts">{q.opts.map((o) => <button key={o} onClick={() => pick(o)}>{o}</button>)}</div>
        <div className="wake-bar"><i style={{ width: `${(q.left / 12) * 100}%` }} /></div>
        <p className="muted">Answer within {Math.max(0, q.left)} s, otherwise the alarm sounds.</p>
      </div>
    </div>
  )
}
