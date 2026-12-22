import React, { useState } from 'react'
import axios from 'axios'
import { LOCAL } from '../lib/api'

export default function SessionPanel({ status, onChange, voice, setVoice, defaultDriver }) {
  const [mode, setMode] = useState('browser')
  const [driver, setDriver] = useState(defaultDriver || 'Driver')
  const [dsrc, setDsrc] = useState('0')
  const [rsrc, setRsrc] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const start = async () => {
    setBusy(true); setError('')
    try {
      await axios.post('/api/session/start', {
        mode, driver_name: driver || 'Driver',
        driver_source: mode === 'camera' ? dsrc : null, road_source: mode === 'camera' ? rsrc : null,
      })
      onChange('started')
    } catch (e) {
      setError(e.response?.data?.detail || e.message)
    } finally { setBusy(false) }
  }
  const stop = async () => { setBusy(true); await axios.post('/api/session/stop'); setBusy(false); onChange('stopped') }

  return (
    <section className="card session">
      <h2>Session</h2>
      {status.running ? (
        <div className="row">
          <p className="grow">Monitoring <b>{status.driver}</b> · {status.mode === 'simulate' ? 'simulated drive' : status.mode === 'browser' ? 'browser webcam' : 'live cameras'}</p>
          <button className="btn danger" onClick={stop} disabled={busy}>Stop session</button>
        </div>
      ) : (
        <>
          <div className="row wrap">
            <label>Driver<input value={driver} onChange={(e) => setDriver(e.target.value)} /></label>
            <label>Source
              <select value={mode} onChange={(e) => setMode(e.target.value)}>
                <option value="browser">Browser webcam (recommended – shows face points)</option>
                {!LOCAL && <option value="simulate">Simulated drive (no camera)</option>}
                {!LOCAL && <option value="camera">Server cameras / video files (advanced)</option>}
              </select>
            </label>
            {mode === 'camera' && (<>
              <label>Driver camera<input value={dsrc} onChange={(e) => setDsrc(e.target.value)} placeholder="0, file path or RTSP url" /></label>
              <label>Road camera<input value={rsrc} onChange={(e) => setRsrc(e.target.value)} placeholder="optional" /></label>
            </>)}
            <button className="btn primary" onClick={start} disabled={busy}>Start session</button>
          </div>
          {error && <p className="error">{error}</p>}
          {status.error && <p className="error">Last session ended: {status.error}</p>}
        </>
      )}
      <label className="check"><input type="checkbox" checked={voice} onChange={(e) => setVoice(e.target.checked)} /> Speak alerts (voice)</label>
    </section>
  )
}
