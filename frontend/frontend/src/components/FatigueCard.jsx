import React from 'react'

export default function FatigueCard({ stats, running }) {
  const f = Math.round(stats.fatigue)
  const lvl = f >= 65 ? ['bad', '😵 Take a break now', 'Pull over at the next safe place. A 15-minute rest and a drink of water help more than a loud radio.']
    : f >= 35 ? ['warn', '🥱 Getting tired', 'Fatigue is building. Plan a rest stop within the next 10 to 15 minutes.']
    : ['ok', '😃 Alert and fresh', 'You are in good shape. Keep your eyes on the road.']
  return (
    <section className={`card fatigue-card ${lvl[0]}`}>
      <h2>Fatigue &amp; break advisor</h2>
      <div className="f-bar"><div className="f-fill" style={{ width: `${f}%` }} /><div className="f-pin" style={{ left: `${f}%` }}>{f}</div></div>
      <div className="f-scale"><span>Fresh</span><span>Tired</span><span>Exhausted</span></div>
      <h3 className="f-title">{running ? lvl[1] : 'Waiting for a session'}</h3>
      <p className="muted">{running ? lvl[2] : 'Fatigue grows with drive time, long eye closures and yawns.'}</p>
      {running && f >= 35 && (
        <a className="btn-link" target="_blank" rel="noreferrer" href="https://www.google.com/maps/search/rest+stops+near+me">☕ Find rest stops nearby</a>
      )}
    </section>
  )
}
