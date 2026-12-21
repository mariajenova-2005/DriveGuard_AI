import React, { useCallback, useEffect, useState } from 'react'
import axios from 'axios'
import useTelemetry from './hooks/useTelemetry'
import useBeep from './hooks/useBeep'
import useVoice from './hooks/useVoice'
import RiskGauge from './components/RiskGauge'
import SignalBars from './components/SignalBars'
import ExplanationPanel from './components/ExplanationPanel'
import RiskTimeline from './components/RiskTimeline'
import AlertBanner from './components/AlertBanner'
import CameraFeed from './components/CameraFeed'
import BrowserLab from './components/BrowserLab'
import AlertnessChallenge from './components/AlertnessChallenge'
import SessionPanel from './components/SessionPanel'
import HistoryPanel from './components/HistoryPanel'
import GesturePanel from './components/GesturePanel'
import DetailPanel from './components/DetailPanel'
import Background from './components/Background'
import Scene3D from './components/Scene3D'
import ScoreCard from './components/ScoreCard'
import FatigueCard from './components/FatigueCard'
import EventFeed from './components/EventFeed'
import VoiceCommands from './components/VoiceCommands'
import TripSummary from './components/TripSummary'
import useDriveStats from './hooks/useDriveStats'
import { speak } from './hooks/useVoice'
import AccidentGuard from './components/AccidentGuard'
import EmergencyBar from './components/EmergencyBar'

export default function App({ user }) {
  const { tel, history, connected, stopped, reset } = useTelemetry()
  const [status, setStatus] = useState({ running: false })
  const [voice, setVoice] = useState(true)
  const [beep, setBeep] = useState(true)
  const [test, setTest] = useState(false)
  const [refresh, setRefresh] = useState(0)

  const loadStatus = useCallback(() => axios.get('/api/session/current').then((r) => setStatus(r.data)).catch(() => {}), [])
  useEffect(() => { loadStatus() }, [loadStatus, stopped])

  const onChange = (what) => {
    if (what === 'started') reset()
    loadStatus(); setRefresh((n) => n + 1)
  }

  const running = status.running && !stopped
  const level = tel?.risk?.level || 'LOW'
  const gs = tel?.gesture
  useBeep(beep, tel, running, test)
  useVoice(voice, tel, running)
  const { stats, summary, dismiss } = useDriveStats(tel, running)

  useEffect(() => {      // spoken advice when fatigue becomes high
    if (voice && stats.fatigueAlert > 0) speak('Fatigue level is high. Please take a break at the next safe place.', true)
  }, [stats.fatigueAlert])

  useEffect(() => {      // 3D tilt on every card under the pointer
    const mv = (e) => { const c = e.target.closest?.('.card'); if (!c) return; const r = c.getBoundingClientRect()
      c.style.setProperty('--rx', `${-((e.clientY - r.top) / r.height - 0.5) * 8}deg`); c.style.setProperty('--ry', `${((e.clientX - r.left) / r.width - 0.5) * 10}deg`) }
    const out = (e) => { const c = e.target.closest?.('.card'); if (c && !c.contains(e.relatedTarget)) { c.style.setProperty('--rx', '0deg'); c.style.setProperty('--ry', '0deg') } }
    document.addEventListener('pointermove', mv); document.addEventListener('mouseout', out)
    return () => { document.removeEventListener('pointermove', mv); document.removeEventListener('mouseout', out) }
  }, [])

  return (
    <div className={`app lvl-${level.toLowerCase()}`}>
      <Background level={level} />
      {(gs?.emergency || level === 'CRITICAL' || test) && (
        <div className={`vignette ${gs?.emergency ? 'sos' : ''}`}><span>{gs?.emergency ? '🚨 EMERGENCY MODE 🚨' : '⚠ CRITICAL RISK ⚠'}</span></div>
      )}
      {gs?.emergency && <EmergencyBar user={user} />}
      <AlertnessChallenge tel={tel} running={running} voice={voice}
        onEscalate={() => { setTest(true); speak('Driver unresponsive. Pull over safely.', true); setTimeout(() => setTest(false), 10000) }} />
      <AccidentGuard tel={tel} user={user} running={running} />
      <header>
        <h1>🛡️ DriveGuard AI</h1>
        <span className={`conn ${connected ? 'on' : ''}`}>{connected ? 'Connected' : 'Reconnecting…'}</span>
        {tel && running && <span className="fps">{tel.fps} fps · forecast: {tel.prediction.backend}</span>}
      </header>

      <AlertBanner alert={tel?.alert} level={level} running={running} />
      <Scene3D tel={tel} running={running} level={level} user={user} />
      <label className="beep-toggle"><input type="checkbox" checked={beep} onChange={(e) => setBeep(e.target.checked)} /> Loud alarm on drowsiness / critical risk</label>
      <button className="test-btn" onClick={() => setTest((t) => !t)}>{test ? '■ Stop test alarm' : '▶ Test alarm'}</button>

      <div className="extras">
        <ScoreCard stats={stats} running={running} />
        <FatigueCard stats={stats} running={running} />
        <EventFeed events={stats.events} />
        <VoiceCommands running={running} />
      </div>

      <main>
        <section className="card cams-card">
          {running && status.mode === 'browser'
            ? <BrowserLab key={status.session_id} tel={tel} />
            : <CameraFeed running={running} sessionId={status.session_id} />}
        </section>

        <section className="card gauge-card">
          <h2>Current risk</h2>
          <RiskGauge score={tel?.risk?.score ?? 0} level={level} predicted={tel?.prediction?.predicted_score}
                     horizon={tel?.prediction?.horizon_s} ready={tel?.prediction?.ready && running} />
        </section>

        <section className="card signals-card">
          <h2>Signals</h2>
          <SignalBars signals={tel?.signals} />
        </section>

        <ExplanationPanel explanation={tel?.explanation} prediction={tel?.prediction} level={level} />
        <RiskTimeline history={history} />
        <SessionPanel status={status} onChange={onChange} voice={voice} setVoice={setVoice} defaultDriver={user?.full_name} />
        <HistoryPanel refreshKey={refresh} />
      </main>

      <div className="extra-row">
        <GesturePanel gesture={gs} running={running} />
        {gs?.detail && <DetailPanel tel={tel} />}
      </div>
      <TripSummary s={summary} user={user} onClose={dismiss} />
    </div>
  )
}
