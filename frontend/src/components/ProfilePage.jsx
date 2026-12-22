import { LOCAL } from '../lib/api'
import React, { useCallback, useEffect, useRef, useState } from 'react'
import axios from 'axios'
import { Fields, KINDS, errMsg, fileToDataUrl } from '../profile.jsx'
import CameraCapture from './CameraCapture'

function DocCard({ kind, label, doc, reload }) {
  const [thumb, setThumb] = useState(null), [cam, setCam] = useState(false), [msg, setMsg] = useState('')
  const inp = useRef(null)
  useEffect(() => {
    let url; setThumb(null)
    if (doc && doc.mime.startsWith('image/')) axios.get(`/api/account/docs/${doc.id}/file`, { responseType: 'blob' }).then((r) => setThumb(url = URL.createObjectURL(r.data))).catch(() => {})
    return () => url && URL.revokeObjectURL(url)
  }, [doc?.id])
  const send = async (dataUrl, name) => {
    setMsg('Uploading…')
    try { await axios.post('/api/account/docs', { kind, filename: name, data_url: dataUrl }); setMsg('Saved ✓'); reload() } catch (e) { setMsg('⚠ ' + errMsg(e)) }
  }
  const pick = async (e) => { const f = e.target.files[0]; e.target.value = ''; if (f) { try { await send(await fileToDataUrl(f), f.name) } catch (x) { setMsg('⚠ ' + x.message) } } }
  const download = async () => {
    const r = await axios.get(`/api/account/docs/${doc.id}/file?download=1`, { responseType: 'blob' })
    const a = document.createElement('a'); a.href = URL.createObjectURL(r.data); a.download = `${kind}_${doc.id}.${doc.mime === 'application/pdf' ? 'pdf' : 'jpg'}`; a.click()
  }
  const del = async () => { if (confirm('Delete this document?')) { await axios.delete(`/api/account/docs/${doc.id}`); reload() } }
  return (
    <div className="doc-card card">
      <h3>{label}</h3>
      <div className="thumb">{thumb ? <img src={thumb} alt={label} /> : <span>{doc ? '📄' : 'No file yet'}</span>}</div>
      <div className="row">
        <button onClick={() => setCam(true)}>📷 Camera</button>
        <button onClick={() => inp.current.click()}>🖼 Gallery</button>
        {doc && <button className="ghost" onClick={download}>⬇ Download</button>}
        {doc && <button className="ghost" onClick={del}>🗑</button>}
      </div>
      <input ref={inp} type="file" accept="image/*,application/pdf" hidden onChange={pick} />
      {msg && <p className="muted small">{msg}</p>}
      {cam && <CameraCapture onClose={() => setCam(false)} onCapture={(d) => { setCam(false); send(d, `${kind}.jpg`) }} />}
    </div>
  )
}

function AlertSetup() {
  const [st, setSt] = useState(null), [log, setLog] = useState([]), [msg, setMsg] = useState('')
  const load = () => { axios.get('/api/account/notify-status').then((r) => setSt(r.data)).catch(() => {}); axios.get('/api/account/emergency/log').then((r) => setLog(r.data)).catch(() => {}) }
  useEffect(load, [])
  const test = async () => {
    setMsg('Sending test alert…')
    try { const { data } = await axios.post('/api/account/emergency', { reason: 'Test alert from profile', test: true }); setMsg(data.sent ? '✅ Test alert delivered to ' + data.contact : '⚠ Not delivered: ' + data.results.map((r) => `${r.channel} ${r.detail}`).join('; ')); load() }
    catch (e) { setMsg('⚠ ' + errMsg(e)) }
  }
  return (
    <section className="card">
      <h2>🚨 Emergency alert delivery</h2>
      <p className="muted">After a suspected accident (or SOS / wave), your contact is alerted automatically unless you cancel within the countdown. Save your profile first.</p>
      {st && !st.local && <div className="g-status">{[['email', 'E-mail'], ['sms', 'SMS'], ['whatsapp', 'WhatsApp']].map(([k, n]) => <span key={k} className={`pill ${st[k] ? 'ok' : 'warn'}`}>{n}: {st[k] ? 'ready' : 'not set up'}</span>)}</div>}
      {st?.local && <p className="muted">Online version: websites cannot send SMS or e-mail by themselves. When an accident is detected you get big one-tap WhatsApp / SMS / Call buttons for your contact. For fully automatic alerts, run the project on your laptop with the .env settings.</p>}
      {st && !st.local && !st.email && !st.sms && <p className="form-err">No channel is configured, so alerts cannot reach your contact. Copy the “Emergency alerts” lines from .env.example into a file named .env, fill them in and restart the server.</p>}
      <div className="row"><button onClick={test}>📨 Send test alert now</button><span className="muted">{msg}</span></div>
      {log.length > 0 && <table className="a-log"><tbody>{log.slice(0, 6).map((l) => <tr key={l.id}><td>{new Date(l.at + 'Z').toLocaleString()}</td><td>{l.reason}</td><td>{l.results.map((r) => `${r.ok ? '✓' : '✗'} ${r.channel}`).join('  ')}</td></tr>)}</tbody></table>}
    </section>
  )
}

export default function ProfilePage({ user, onUser }) {
  const [f, setF] = useState(user), [docs, setDocs] = useState([]), [msg, setMsg] = useState('')
  const reload = useCallback(() => axios.get('/api/account/docs').then((r) => setDocs(r.data)).catch(() => {}), [])
  useEffect(() => { reload() }, [reload])
  const save = async () => {
    try { const { data } = await axios.put('/api/account/me', f); onUser(data); setF(data); setMsg('Profile saved ✓') } catch (e) { setMsg('⚠ ' + errMsg(e)) }
    setTimeout(() => setMsg(''), 6000)
  }
  return (
    <div className="profile">
      <section className="card">
        <h2>My profile <small className="muted">saved on this computer</small></h2>
        <Fields values={f} onChange={(k, v) => setF((o) => ({ ...o, [k]: v }))} />
        <div className="row"><button onClick={save}>💾 Save profile</button></div>
        {msg && <p className={msg.startsWith('⚠') ? 'form-err' : 'muted'}>{msg}</p>}
      </section>
      <AlertSetup />
      <section>
        <h2>My documents <small className="muted">stored on this computer · download any time</small></h2>
        <div className="doc-grid">
          {KINDS.map(([k, label]) => <DocCard key={k} kind={k} label={label} doc={docs.find((d) => d.kind === k)} reload={reload} />)}
        </div>
      </section>
    </div>
  )
}
