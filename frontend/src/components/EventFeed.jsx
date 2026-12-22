import React from 'react'

export default function EventFeed({ events }) {
  return (
    <section className="card feed-card">
      <h2>Live event feed</h2>
      {events.length === 0 && <p className="muted">Events appear here as they happen.</p>}
      <ul className="evlist">
        {events.slice(0, 8).map((e) => (
          <li key={e.id} className={e.tone}><span className="ev-ic">{e.icon}</span><span className="ev-tx">{e.text}</span>
            <time>{e.at.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}</time></li>
        ))}
      </ul>
    </section>
  )
}
