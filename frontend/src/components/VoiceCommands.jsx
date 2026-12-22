import React, { useEffect, useRef, useState } from 'react'
import axios from 'axios'

const MAP = [
  [/(help|emergency|sos|accident)/, 'wave', 'Emergency'],
  [/(i am okay|i'm okay|i am ok|i'm ok|cancel|stop alert|false alarm)/, 'two_fingers', 'Cancel / confirm'],
  [/(silence|quiet|mute|shut up)/, 'open_palm', 'Silence alerts'],
  [/(acknowledge|got it|understood|thank)/, 'thumbs_up', 'Acknowledge'],
  [/(more info|details|show details)/, 'one_finger', 'Detail view'],
]

export default function VoiceCommands({ running }) {
  const SR = typeof window !== 'undefined' && (window.SpeechRecognition || window.webkitSpeechRecognition)
  const [on, setOn] = useState(false), [heard, setHeard] = useState(''), [act, setAct] = useState('')
  const rec = useRef(null), want = useRef(false), runRef = useRef(running)
  runRef.current = running

  useEffect(() => {
    if (!SR) return
    want.current = on
    if (!on) { rec.current?.stop(); return }
    const r = new SR(); rec.current = r
    r.continuous = true; r.interimResults = false; r.lang = 'en-IN'
    r.onresult = (e) => {
      const text = e.results[e.results.length - 1][0].transcript.toLowerCase().trim(); setHeard(text)
      const hit = MAP.find(([re]) => re.test(text))
      if (hit && runRef.current) { axios.post(`/api/gesture/${hit[1]}`).then(() => setAct(`✔ ${hit[2]}`)).catch(() => setAct('⚠ failed')) }
      else if (hit) setAct('Start a session first')
      setTimeout(() => setAct(''), 3000)
    }
    r.onend = () => { if (want.current) { try { r.start() } catch { /* already started */ } } }
    r.onerror = (e) => { if (e.error === 'not-allowed' || e.error === 'service-not-allowed') { want.current = false; setOn(false); setHeard('Microphone blocked: allow it in the address bar') } }
    try { r.start() } catch { /* ignore */ }
    return () => { want.current = false; r.onend = null; try { r.stop() } catch { /* ignore */ } }
  }, [on])

  return (
    <section className="card voice-card">
      <h2>Voice commands <small className="muted">hands-free</small></h2>
      {!SR ? <p className="muted">Voice commands need Google Chrome or Edge.</p> : (
        <>
          <button className={on ? 'mic on' : 'mic'} onClick={() => setOn(!on)}>{on ? '🎙 Listening… (click to stop)' : '🎤 Enable voice commands'}</button>
          <div className="heard">{on ? (heard ? `“${heard}”` : 'Say a command…') : 'Off'} {act && <b className="act">{act}</b>}</div>
          <ul className="cmds">
            <li><b>“Help” / “SOS”</b> emergency countdown</li><li><b>“I'm okay” / “Cancel”</b> cancel alert</li>
            <li><b>“Silence”</b> mute alerts 30 s</li><li><b>“Got it”</b> acknowledge</li>
          </ul>
        </>
      )}
    </section>
  )
}
