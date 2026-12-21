import React from 'react'

const ROWS = [
  ['drowsiness', 'Drowsiness'], ['distraction', 'Distraction'], ['phone', 'Phone usage'],
  ['lane', 'Lane deviation'], ['proximity', 'Vehicle proximity'], ['closing_speed', 'Closing speed'],
]
const tone = (v) => (v >= 0.75 ? 'var(--red)' : v >= 0.5 ? 'var(--orange)' : v >= 0.3 ? 'var(--amber)' : 'var(--safe)')

export default function SignalBars({ signals = {} }) {
  return (
    <ul className="signals">
      {ROWS.map(([k, label]) => {
        const v = signals[k] ?? 0
        return (
          <li key={k}>
            <span className="s-label">{label}</span>
            <span className="s-track" role="progressbar" aria-valuenow={Math.round(v * 100)} aria-label={label}>
              <span className="s-fill" style={{ width: `${v * 100}%`, background: tone(v) }} />
            </span>
            <span className="s-val">{Math.round(v * 100)}%</span>
          </li>
        )
      })}
    </ul>
  )
}
