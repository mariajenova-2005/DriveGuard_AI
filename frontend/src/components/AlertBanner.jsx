import React from 'react'
import { LEVEL_COLOR } from '../hooks/useTelemetry'

export default function AlertBanner({ alert, level, running }) {
  if (!running) return <div className="banner idle">No active session. Start one to begin monitoring.</div>
  const kind = alert?.kind
  const shown = alert?.level && alert.level !== 'LOW' ? alert.level : kind === 'predictive' ? 'MODERATE' : 'LOW'
  return (
    <div className={`banner ${shown.toLowerCase()}`} style={{ '--tone': LEVEL_COLOR[shown] }} role="status" aria-live="assertive">
      <strong>{alert?.message || 'Driver attentive.'}</strong>
      {alert?.reasons?.length > 0 && shown !== 'LOW' && <span className="banner-why">{alert.reasons.join('  ·  ')}</span>}
    </div>
  )
}
