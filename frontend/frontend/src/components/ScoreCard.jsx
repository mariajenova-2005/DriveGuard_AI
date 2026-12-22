import React from 'react'
import { BADGES } from '../hooks/useDriveStats'

const grade = (s) => (s >= 90 ? 'A' : s >= 75 ? 'B' : s >= 60 ? 'C' : s >= 40 ? 'D' : 'F')
const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

export default function ScoreCard({ stats, running }) {
  const R = 54, C = 2 * Math.PI * R, sc = Math.round(stats.score)
  const color = sc >= 75 ? '#4ade80' : sc >= 50 ? '#fbbf24' : '#f43f5e'
  return (
    <section className="card score-card">
      <h2>Safety score</h2>
      <div className="score-top">
        <svg viewBox="0 0 130 130" className="ring">
          <circle cx="65" cy="65" r={R} className="ring-bg" />
          <circle cx="65" cy="65" r={R} className="ring-fg" style={{ stroke: color, strokeDasharray: `${(C * sc) / 100} ${C}` }} />
          <text x="65" y="62" className="ring-num">{sc}</text>
          <text x="65" y="84" className="ring-grade" style={{ fill: color }}>Grade {grade(sc)}</text>
        </svg>
        <div className="score-meta">
          <div>🔥 Attentive streak <b>{mmss(stats.streak)}</b></div>
          <div>🏆 Best streak <b>{mmss(stats.bestStreak)}</b></div>
          <div>⏱ Drive time <b>{mmss(stats.driveS)}</b></div>
          <div>⭐ Best score <b>{stats.best}</b></div>
          {!running && <div className="muted">Start a session to earn points.</div>}
        </div>
      </div>
      <div className="badges">
        {BADGES.map(([k, icon, name, how, prog]) => {
          const p = prog(stats), got = stats.earned.includes(k) || p >= 1
          return (
            <div key={k} className={`badge ${got ? 'got' : ''}`} title={`${name}: ${how}`}>
              <span className="b-ic">{icon}</span><span className="b-nm">{name}</span>
              <i style={{ width: `${Math.round((got ? 1 : p) * 100)}%` }} />
            </div>
          )
        })}
      </div>
    </section>
  )
}
