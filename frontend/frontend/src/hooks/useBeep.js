import { useEffect, useRef } from 'react'

// LOUD continuous alarm (Web Audio). CRITICAL/emergency = siren sweep, drowsiness = steady harsh tone.
// Stops ~0.8 s after the danger ends. `force` lets the Test button trigger it. Needs one user click on the page first.
export default function useBeep(enabled, tel, running, force) {
  const eng = useRef(null)
  const stopTimer = useRef(null)

  const stop = () => {
    const e = eng.current; if (!e) return
    try { e.master.gain.setTargetAtTime(0, e.ctx.currentTime, 0.03); setTimeout(() => { e.nodes.forEach((n) => { try { n.stop() } catch {} }); e.ctx.close() }, 200) } catch {}
    eng.current = null
  }
  const start = () => {
    const AC = window.AudioContext || window.webkitAudioContext
    const ctx = new AC(); ctx.resume()
    const master = ctx.createGain(); master.gain.value = 1
    const comp = ctx.createDynamicsCompressor(); comp.threshold.value = -6; comp.ratio.value = 12
    const o1 = ctx.createOscillator(); o1.type = 'square'
    const o2 = ctx.createOscillator(); o2.type = 'sawtooth'; o2.detune.value = 12
    const lfo = ctx.createOscillator(); lfo.frequency.value = 2.6
    const lfoGain = ctx.createGain()
    lfo.connect(lfoGain); lfoGain.connect(o1.frequency); lfoGain.connect(o2.frequency)
    const g1 = ctx.createGain(); g1.gain.value = 0.55
    const g2 = ctx.createGain(); g2.gain.value = 0.45
    o1.connect(g1); o2.connect(g2); g1.connect(master); g2.connect(master); master.connect(comp); comp.connect(ctx.destination)
    ;[o1, o2, lfo].forEach((n) => n.start())
    eng.current = { ctx, master, o1, o2, lfoGain, nodes: [o1, o2, lfo] }
  }

  useEffect(() => {
    const g = tel?.gesture
    const critical = force || g?.emergency || tel?.risk?.level === 'CRITICAL'
    const drowsy = (tel?.signals?.drowsiness ?? 0) >= 0.5
    const silenced = g?.silenced && !g?.emergency && !force
    const mode = !enabled || (!running && !force) || silenced ? null : critical ? 'critical' : drowsy ? 'drowsy' : null
    if (mode) {
      clearTimeout(stopTimer.current); stopTimer.current = null
      try { if (!eng.current) start() } catch { return }
      const e = eng.current, t = e.ctx.currentTime
      const base = mode === 'critical' ? 1150 : 950
      e.o1.frequency.setTargetAtTime(base, t, 0.02); e.o2.frequency.setTargetAtTime(base, t, 0.02)
      e.lfoGain.gain.setTargetAtTime(mode === 'critical' ? 380 : 0, t, 0.02)
      e.master.gain.setTargetAtTime(window.__dgSpeaking ? 0.2 : 1, t, 0.05)   // duck under the spoken warning
    } else if (eng.current && !stopTimer.current) {
      stopTimer.current = setTimeout(() => { stop(); stopTimer.current = null }, 800)
    }
  }, [tel, enabled, running, force])

  useEffect(() => () => { clearTimeout(stopTimer.current); stop() }, [])
}
