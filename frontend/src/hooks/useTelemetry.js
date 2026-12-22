import { wsUrl, LOCAL } from '../lib/api'
import { localTelemetry } from '../lib/local'
import { useEffect, useRef, useState } from 'react'

const HISTORY_S = 90       // seconds of history kept for the timeline
const SAMPLE_S = 0.5       // one history point per 0.5 s

export const LEVEL_COLOR = {
  LOW: 'var(--safe)', MODERATE: 'var(--amber)', HIGH: 'var(--orange)', CRITICAL: 'var(--red)',
}

/** Connects to /ws, reconnects on drop, and keeps a rolling history for charts. */
export default function useTelemetry() {
  const [tel, setTel] = useState(null)
  const [history, setHistory] = useState([])
  const [connected, setConnected] = useState(false)
  const [stopped, setStopped] = useState(null)
  const lastSample = useRef(0)

  useEffect(() => {
    let ws, timer, closed = false
    const onMsg = (m) => {
      if (m.event === 'stopped') { setStopped(m); return }
      setStopped(null); setTel(m)
      if (m.t - lastSample.current >= SAMPLE_S) {
        lastSample.current = m.t
        setHistory((h) => [...h, { t: m.t, risk: m.risk.score, predicted: m.prediction.predicted_score, horizon: m.prediction.horizon_s, ready: m.prediction.ready }].filter((q) => q.t >= m.t - HISTORY_S))
      }
    }
    if (LOCAL) { setConnected(true); return localTelemetry.subscribe(onMsg) }
    const connect = () => {
      ws = new WebSocket(wsUrl())
      ws.onopen = () => setConnected(true)
      ws.onclose = () => {
        setConnected(false)
        if (!closed) timer = setTimeout(connect, 1500)
      }
      ws.onmessage = (e) => {
        const m = JSON.parse(e.data)
        if (m.event === 'stopped') { setStopped(m); return }
        setStopped(null)
        setTel(m)
        if (m.t - lastSample.current >= SAMPLE_S) {
          lastSample.current = m.t
          setHistory((h) => {
            const next = [...h, { t: m.t, risk: m.risk.score, predicted: m.prediction.predicted_score,
                                  horizon: m.prediction.horizon_s, ready: m.prediction.ready }]
            const cutoff = m.t - HISTORY_S
            return next.filter((p) => p.t >= cutoff)
          })
        }
      }
    }
    connect()
    return () => { closed = true; clearTimeout(timer); ws && ws.close() }
  }, [])

  const reset = () => { setHistory([]); setTel(null); lastSample.current = 0 }
  return { tel, history, connected, stopped, reset }
}
