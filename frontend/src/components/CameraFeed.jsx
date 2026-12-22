import { API } from '../lib/api'
import React, { useState } from 'react'

export default function CameraFeed({ running, sessionId }) {
  const [err, setErr] = useState({})
  const src = (w) => `${API}/api/stream/${w}.mjpg?s=${sessionId ?? 0}`
  const Feed = ({ which, cls, label }) => (
    <figure className={`feed ${cls}`}>
      {running && !err[which] ? (
        <img src={src(which)} alt={`${label} camera`} onError={() => setErr((e) => ({ ...e, [which]: true }))} />
      ) : <div className="feed-empty">{running ? 'No video yet' : 'Camera off'}</div>}
      <figcaption>{label}</figcaption>
    </figure>
  )
  return (
    <div className="cams">
      <Feed which="road" cls="road" label="Road" />
      <Feed which="driver" cls="driver" label="Driver" />
    </div>
  )
}
