import React from 'react'
import { LEVEL_COLOR } from '../hooks/useTelemetry'

const CX = 150, CY = 150, R = 118
const START = 135, SWEEP = 270          // degrees, clockwise from the bottom-left

const pt = (deg, r = R) => {
  const a = (deg * Math.PI) / 180
  return [CX + r * Math.cos(a), CY + r * Math.sin(a)]
}
const arc = (v0, v1, r = R) => {
  const a0 = START + (SWEEP * v0) / 100, a1 = START + (SWEEP * v1) / 100
  const [x0, y0] = pt(a0, r), [x1, y1] = pt(a1, r)
  return `M ${x0} ${y0} A ${r} ${r} 0 ${a1 - a0 > 180 ? 1 : 0} 1 ${x1} ${y1}`
}

const BANDS = [
  [0, 30, 'var(--safe)'], [30, 50, 'var(--amber)'], [50, 75, 'var(--orange)'], [75, 100, 'var(--red)'],
]

export default function RiskGauge({ score = 0, level = 'LOW', predicted, horizon = 3, ready }) {
  const color = LEVEL_COLOR[level]
  const showForecast = ready && predicted != null
  const pAngle = START + (SWEEP * (predicted ?? 0)) / 100
  const [ix, iy] = pt(pAngle, R - 20), [ox, oy] = pt(pAngle, R + 16)
  const delta = showForecast ? predicted - score : 0
  const trend = delta > 5 ? 'rising' : delta < -5 ? 'falling' : 'steady'

  return (
    <div className="gauge" role="img" aria-label={`Risk ${Math.round(score)} percent, ${level.toLowerCase()}`}>
      <svg viewBox="0 0 300 260">
        {BANDS.map(([a, b, c]) => (
          <path key={a} d={arc(a, b)} stroke={c} className="band" />
        ))}
        {score > 0.5 && <path d={arc(0, Math.max(0.6, score))} stroke={color} className="fill" />}
        {showForecast && (
          <g className="forecast">
            <line x1={ix} y1={iy} x2={ox} y2={oy} />
            <circle cx={ox} cy={oy} r="5" />
          </g>
        )}
        <text x={CX} y={CY + 6} className="num" fill={color}>{Math.round(score)}</text>
        <text x={CX} y={CY + 34} className="lvl">{level.toLowerCase()}</text>
      </svg>
      <div className="gauge-foot">
        {showForecast ? (
          <>
            <span className={`trend ${trend}`}>{trend === 'rising' ? '▲' : trend === 'falling' ? '▼' : '●'}</span>
            <span>In {horizon} s: <b>{Math.round(predicted)}</b> {trend !== 'steady' && `(${delta > 0 ? '+' : ''}${Math.round(delta)})`}</span>
          </>
        ) : <span className="muted">Collecting history for the forecast…</span>}
      </div>
    </div>
  )
}
