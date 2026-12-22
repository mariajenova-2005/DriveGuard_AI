import React, { useEffect, useRef, useState } from 'react'
import axios from 'axios'
import { speak } from '../hooks/useVoice'
import { errMsg } from '../profile.jsx'

// Accident detection -> cancellable countdown -> automatic alert to the emergency contact.
export default function AccidentGuard({ tel, user, running }) {
  const [cd, setCd] = useState(null)      // { reason, left, gesture }
  const [res, setRes] = useState(null)
  const act = useRef(null), cool = useRef(0), unresp = useRef(0), lastEvt = useRef(tel?.gesture?.event?.id || 0)
  const gs = tel?.gesture, sim = tel?.mode === 'simulate'
  const has = user.ec_phone || user.ec_email

  const begin = (reason, secs, gesture = false) => {
    if (act.current || Date.now() < cool.current) return
    act.current = { reason, left: secs, gesture }; setCd({ ...act.current }); setRes(null)
    speak(`Accident alert! ${reason}. Emergency contact will be alerted in ${secs} seconds. Show two fingers, or press I am okay, to cancel.`, true)
  }
  const cancel = () => { act.current = null; setCd(null); cool.current = Date.now() + 60000; speak('Alert cancelled. Glad you are safe.') }
  const fire = async () => {
    const reason = act.current.reason; act.current = null; setCd(null); cool.current = Date.now() + 60000
    const pos = await new Promise((r) => navigator.geolocation ? navigator.geolocation.getCurrentPosition((p) => r(p.coords), () => r(null), { timeout: 3000 }) : r(null))
    try {
      const { data } = await axios.post('/api/account/emergency', { reason, lat: pos?.latitude ?? null, lng: pos?.longitude ?? null, risk: tel?.risk?.score ?? null, simulated: sim })
      setRes({ ok: data.sent, contact: data.contact, results: data.results, sim, local: data.local })
      speak(data.sent ? (sim ? 'Simulation: emergency alert would be sent now.' : `Emergency alert sent to ${data.contact}.`) : data.local ? `Emergency. Tap the screen to alert ${data.contact}, or call now.` : 'Warning. The emergency alert could not be delivered. Call your contact now.', true)
    } catch (e) { setRes({ ok: false, error: errMsg(e) }); speak('Warning. The emergency alert could not be sent.', true) }
  }

  useEffect(() => {                                   // triggers
    if (!running || !tel || !has) return
    if (gs?.emergency) begin('Emergency mode activated by the driver', 5, true)
    const ttc = tel.details?.ttc_s
    if (ttc != null && ttc <= 0.8 && (tel.signals?.proximity ?? 0) >= 0.8) begin('Possible collision detected', 15)
    if ((tel.signals?.drowsiness ?? 0) >= 0.9 && tel.risk?.level === 'CRITICAL') {
      unresp.current = unresp.current || Date.now()
      if (Date.now() - unresp.current > 8000) begin('Driver appears unresponsive', 15)
    } else unresp.current = 0
    if (act.current?.gesture && gs && !gs.emergency) cancel()      // two-finger cancel of emergency mode
  }, [tel])

  useEffect(() => {                                   // gesture cancel
    const e = gs?.event
    if (!e || e.id === lastEvt.current) return
    lastEvt.current = e.id
    if (act.current && (e.name === 'two_fingers' || e.name === 'thumbs_up')) cancel()
  }, [gs?.event?.id])

  useEffect(() => {                                   // countdown
    if (!cd) return
    const id = setInterval(() => {
      if (!act.current) return
      act.current.left -= 1; setCd({ ...act.current })
      if (act.current.left === 10 || act.current.left === 5) speak(`Alert in ${act.current.left} seconds. Show two fingers to cancel.`, true)
      if (act.current.left <= 0) fire()
    }, 1000)
    return () => clearInterval(id)
  }, [!!cd])

  useEffect(() => { if (res) { const id = setTimeout(() => setRes(null), 15000); return () => clearTimeout(id) } }, [res])
  if (!running && !cd && !res) return null
  return (
    <>
      {running && !cd && <button className="sos-btn" onClick={() => begin('SOS button pressed by the driver', 5)}>🆘 SOS</button>}
      {cd && (
        <div className="ag-overlay"><div className="ag-box">
          <h2>🚨 {cd.reason}</h2>
          <div className="ag-num">{cd.left}</div>
          <p>{has ? <>Alerting <b>{user.ec_name}</b> {user.ec_phone} in {cd.left} s</> : 'No emergency contact saved'}{sim && ' — SIMULATION: nothing will be sent'}</p>
          <button className="ok-btn" onClick={cancel}>✔ I'M OK – CANCEL</button>
          <p className="muted">or show ✌️ two fingers / 👍 thumbs up to the camera</p>
        </div></div>
      )}
      {res && (
        <div className={`ag-result ${res.ok ? 'good' : 'bad'}`}>
          {res.error ? `⚠ ${res.error}` : res.ok ? `✅ ${res.sim ? 'Simulated alert for' : 'Alert sent to'} ${res.contact} (${res.results.filter((r) => r.ok).map((r) => r.channel).join(', ')})`
            : res.local ? <>⚠ This online version cannot send automatically. Tap to alert {res.contact}: {res.results.map((r) => <a key={r.channel} href={r.url} target="_blank" rel="noreferrer" style={{ color: '#fff', marginRight: 12, fontWeight: 700 }}>{r.channel === 'call' ? '📞 Call' : r.channel === 'sms' ? '💬 SMS' : '🟢 WhatsApp'}</a>)}</>
            : `⚠ Alert NOT delivered: ${res.results.map((r) => `${r.channel} ${r.detail}`).join('; ')}. Set up e-mail/SMS (see .env.example) and call your contact.`}
        </div>
      )}
    </>
  )
}
