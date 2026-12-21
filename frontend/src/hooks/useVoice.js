import { useEffect, useRef } from 'react'

// Strong, clear voice: best available English voice, raised pitch, warnings spoken twice.
function strong(text, urgent) {
  const u = new SpeechSynthesisUtterance(urgent ? `${text} ${text}` : text)
  const vs = window.speechSynthesis.getVoices()
  u.voice = vs.find((v) => /Google US English|Microsoft (David|Mark|Zira)/i.test(v.name)) || vs.find((v) => v.lang?.startsWith('en')) || null
  u.volume = 1; u.pitch = urgent ? 1.25 : 1.1; u.rate = urgent ? 1.0 : 0.95
  return u
}

export function speak(text, urgent = false) {
  if (!window.speechSynthesis) return
  window.speechSynthesis.cancel()
  const u = strong(text, urgent)
  u.onstart = () => { window.__dgSpeaking = true }; u.onend = u.onerror = () => { window.__dgSpeaking = false }
  window.speechSynthesis.speak(u)
}

const MSG = [
  ['drowsiness', 'Drowsiness detected. Please stay alert.'],
  ['distraction', 'Driver distraction detected.'],
  ['phone', 'Phone usage detected. Put the phone down.'],
  ['proximity', 'Vehicle ahead is too close.'],
  ['lane', 'Lane deviation detected.'],
]

// Spoken warnings every ~6.5 s while danger persists (with the alarm beep) + spoken feedback for every gesture.
export default function useVoice(enabled, tel, running) {
  const last = useRef(0)
  const lastEvt = useRef(0)
  const evt = tel?.gesture?.event

  useEffect(() => {                         // gesture feedback: "Thumbs up detected. Warning acknowledged."
    if (!enabled || !evt || evt.id === lastEvt.current || !window.speechSynthesis) return
    lastEvt.current = evt.id
    if (tel.gesture.voice_muted && evt.name !== 'pinch') return
    speak(`${evt.label} detected. ${evt.action}.`, false)
    last.current = Date.now()
  }, [evt?.id, enabled])

  useEffect(() => {
    const g = tel?.gesture
    if (!enabled || !running || !tel || !window.speechSynthesis || g?.voice_muted) return
    const s = tel.signals || {}, lvl = tel.risk?.level
    let text = null
    if (g?.emergency) text = 'Emergency mode activated. Stay calm and pull over safely.'
    else if (!g?.silenced && !g?.acknowledged) {
      const top = MSG.filter(([k]) => (s[k] ?? 0) >= 0.5).sort((a, b) => s[b[0]] - s[a[0]])[0]
      if (lvl === 'CRITICAL') text = 'Critical risk! ' + (top ? top[1] : 'Slow down.')
      else if (top || lvl === 'HIGH') text = top ? top[1] : tel.alert?.speak || 'High risk detected.'
    }
    const now = Date.now()
    if (!text || now - last.current < 6500 || window.speechSynthesis.speaking) return
    last.current = now
    const u = strong(text, true)
    u.onstart = () => { window.__dgSpeaking = true }
    u.onend = u.onerror = () => { window.__dgSpeaking = false }
    window.speechSynthesis.speak(u)
  }, [tel, enabled, running])
}
