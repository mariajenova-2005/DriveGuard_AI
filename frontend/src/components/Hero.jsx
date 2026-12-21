import React, { useState } from 'react'

// Animated road scene (pure SVG/CSS) + optional user-supplied GIF at /media/alert.gif.
export default function Hero({ level, running }) {
  const [gifOk, setGifOk] = useState(true)
  const danger = level === 'HIGH' || level === 'CRITICAL'
  return (
    <section className={`hero ${danger ? 'danger' : ''}`}>
      <svg viewBox="0 0 600 140" className="road" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
        <defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#3b1a78"/><stop offset="1" stopColor="#8b5cf6"/></linearGradient></defs>
        <rect width="600" height="140" fill="url(#sky)"/>
        {[...Array(14)].map((_, i) => <circle key={i} className="star" style={{ animationDelay: `${i * .3}s` }} cx={(i * 47 + 20) % 480} cy={(i * 23) % 60 + 6} r="1.4" fill="#fff"/>)}
        <circle cx="500" cy="42" r="26" fill="#f5d0fe" opacity=".85"/>
        <path d="M0 95 L120 60 L220 90 L330 50 L450 92 L600 66 V140 H0Z" fill="#2e1065" opacity=".8"/>
        <rect y="100" width="600" height="40" fill="#1e1b3a"/>
        {[0, 1, 2, 3].map((i) => <line key={i} className="speed" style={{ animationDelay: `${i * .25}s` }} x1="600" x2="520" y1={104 + i * 9} y2={104 + i * 9} stroke="#f5d0fe" strokeWidth="1.5"/>)}
        <line className="dash" x1="0" y1="120" x2="600" y2="120" stroke="#e9d5ff" strokeWidth="3" strokeDasharray="30 24"/>
        <g className="car">
          <polygon className="beam" points="130,100 240,80 240,122" fill="#fef9c3" opacity=".35"/>
          <rect x="60" y="92" width="70" height="22" rx="8" fill="#c084fc"/>
          <rect x="78" y="80" width="34" height="18" rx="6" fill="#a855f7"/>
          <rect x="84" y="84" width="22" height="10" rx="3" fill="#ede9fe"/>
          <circle cx="80" cy="115" r="8" fill="#111"/><circle cx="112" cy="115" r="8" fill="#111"/>
        </g>
      </svg>
      <div className="hero-text">
        <h2>{running ? 'Guardian is watching' : 'Ready to protect you'}</h2>
        <p>Drowsiness · Distraction · Phone · Lane · Proximity</p>
      </div>
      {danger && gifOk && <img className="alert-gif" src="/media/alert.gif" alt="" onError={() => setGifOk(false)} />}
      {danger && <div className="siren" />}
    </section>
  )
}
