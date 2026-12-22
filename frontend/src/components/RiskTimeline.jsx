import React, { useMemo } from 'react'
import { CartesianGrid, ComposedChart, Line, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

/** Past risk (solid) and what the model forecast for each moment (dashed, drawn `horizon` seconds ahead). */
export default function RiskTimeline({ history }) {
  const { rows, span } = useMemo(() => {
    if (history.length < 2) return { rows: [], span: 60 }
    const now = history[history.length - 1].t
    const h = history[history.length - 1].horizon || 3
    const map = new Map()
    const put = (x, key, v) => {
      const k = Math.round(x * 2) / 2
      map.set(k, { ...(map.get(k) || { x: k }), [key]: Math.round(v * 10) / 10 })
    }
    history.forEach((p) => {
      put(p.t - now, 'risk', p.risk)
      if (p.ready) put(p.t - now + h, 'forecast', p.predicted)
    })
    const rows = [...map.values()].sort((a, b) => a.x - b.x)
    return { rows, span: Math.max(30, Math.ceil(-rows[0].x / 10) * 10) }
  }, [history])

  return (
    <section className="card timeline">
      <h2>Risk timeline</h2>
      {rows.length === 0 ? <p className="muted">Start a session to see the live risk curve.</p> : (
        <ResponsiveContainer width="100%" height={210}>
          <ComposedChart data={rows} margin={{ top: 6, right: 12, bottom: 0, left: -18 }}>
            <ReferenceArea y1={75} y2={100} fill="var(--red)" fillOpacity={0.08} />
            <ReferenceArea y1={50} y2={75} fill="var(--orange)" fillOpacity={0.07} />
            <ReferenceArea y1={30} y2={50} fill="var(--amber)" fillOpacity={0.06} />
            <CartesianGrid stroke="var(--line)" vertical={false} />
            <XAxis dataKey="x" type="number" domain={[-span, 3]} tickFormatter={(v) => (v === 0 ? 'now' : `${v}s`)}
                   stroke="var(--muted)" tick={{ fontSize: 12 }} allowDataOverflow />
            <YAxis domain={[0, 100]} ticks={[0, 30, 50, 75, 100]} stroke="var(--muted)" tick={{ fontSize: 12 }} />
            <ReferenceLine x={0} stroke="var(--muted)" strokeDasharray="2 4" />
            <Tooltip contentStyle={{ background: 'var(--panel)', border: '1px solid var(--line)', borderRadius: 6 }}
                     labelFormatter={(v) => (v === 0 ? 'now' : `${v} s`)} />
            <Line dataKey="risk" name="Risk" stroke="var(--ink)" strokeWidth={2.2} dot={false} isAnimationActive={false} connectNulls />
            <Line dataKey="forecast" name="Forecast" stroke="var(--cyan)" strokeWidth={2} strokeDasharray="5 4" dot={false}
                  isAnimationActive={false} connectNulls />
          </ComposedChart>
        </ResponsiveContainer>
      )}
    </section>
  )
}
