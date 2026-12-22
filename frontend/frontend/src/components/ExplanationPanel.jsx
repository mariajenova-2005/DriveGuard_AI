import React from 'react'

export default function ExplanationPanel({ explanation = [], prediction, level }) {
  const rising = prediction?.reasons || []
  const calm = explanation.length === 0
  return (
    <section className="card">
      <h2>{calm ? 'Nothing is raising the risk' : level === 'LOW' ? 'What is adding to the risk' : 'Why the risk is high'}</h2>
      {calm ? (
        <p className="muted">Driver attentive, lane position steady, no close vehicles.</p>
      ) : (
        <ul className="why">
          {explanation.map((e) => (
            <li key={e.feature}>
              <div className="why-head">
                <span>{e.label}</span>
                <span className="why-pts">+{e.points.toFixed(0)} pts</span>
              </div>
              <div className="why-bar"><span style={{ width: `${Math.min(100, e.share * 100)}%` }} /></div>
              {e.detail && <div className="why-detail">{e.detail}</div>}
            </li>
          ))}
        </ul>
      )}
      {rising.length > 0 && (
        <div className="why-forecast">
          <h3>Why it is expected to get worse</h3>
          <ul>{rising.map((r) => <li key={r.feature}>{r.label}</li>)}</ul>
        </div>
      )}
    </section>
  )
}
