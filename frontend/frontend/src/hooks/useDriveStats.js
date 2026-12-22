import { useEffect, useRef, useState } from 'react'

export const BADGES = [
  ['eagle', '🦅', 'Eagle Eye', 'Stay attentive for 60 s in a row', (s) => Math.min(1, s.bestStreak / 60)],
  ['calm', '🧘', 'Calm Driver', 'Drive 90 s with a score of 90+', (s) => (s.score >= 90 ? Math.min(1, s.driveS / 90) : 0)],
  ['phone', '📵', 'Phone-Free', '60 s of driving with no phone use', (s) => (s.counts.phone ? 0 : Math.min(1, s.driveS / 60))],
  ['clean', '🛡️', 'Clean Run', '90 s with no critical risk', (s) => (s.counts.critical ? 0 : Math.min(1, s.driveS / 90))],
  ['gest', '🖐️', 'Gesture Master', 'Use 4 different gestures', (s) => Math.min(1, s.gestures.length / 4)],
  ['rest', '😌', 'Well Rested', '2 min of driving, low fatigue', (s) => (s.fatigue < 35 ? Math.min(1, s.driveS / 120) : 0)],
]

const fresh = () => ({ score: 100, driveS: 0, streak: 0, bestStreak: 0, fatigue: 0, peak: 0, sumRisk: 0, n: 0,
  counts: { distraction: 0, drowsiness: 0, phone: 0, lane: 0, close: 0, high: 0, critical: 0 }, gestures: [], events: [], fatigueAlert: 0 })

const EDGES = [  // [key, signal, on-threshold, icon, text, tone]
  ['drowsiness', 'drowsiness', 0.5, '😴', 'Drowsiness detected', 'bad'],
  ['distraction', 'distraction', 0.5, '👀', 'Driver distraction', 'warn'],
  ['phone', 'phone', 0.5, '📱', 'Phone usage', 'bad'],
  ['lane', 'lane', 0.6, '↔️', 'Lane deviation', 'warn'],
  ['close', 'proximity', 0.6, '🚗', 'Vehicle too close', 'bad'],
]

function load() { try { return JSON.parse(localStorage.getItem('dg_stats')) || {} } catch { return {} } }
function save(v) { try { localStorage.setItem('dg_stats', JSON.stringify(v)) } catch { /* ignore */ } }

// Turns the telemetry stream into a driving score, streaks, fatigue index, badges, event feed and a trip summary.
export default function useDriveStats(tel, running) {
  const m = useRef(fresh()), act = useRef({}), prev = useRef({ running: false, sid: null, lvl: 'LOW', t: 0, evt: 0, yawn: false, fat: false })
  const [snap, setSnap] = useState(() => ({ ...fresh(), best: load().best || 0, earned: load().earned || [] }))
  const [summary, setSummary] = useState(null)
  const eid = useRef(0)

  const push = (icon, text, tone) => { m.current.events = [{ id: ++eid.current, at: new Date(), icon, text, tone }, ...m.current.events].slice(0, 30) }

  useEffect(() => {
    const p = prev.current, s = m.current
    if (running && !p.running) { m.current = fresh(); act.current = {}; p.t = 0; p.fat = false; setSummary(null); push('🚀', 'Session started', 'ok') }
    if (!running && p.running) {
      const x = m.current
      if (x.driveS >= 5) {
        const earned = BADGES.filter((b) => b[4](x) >= 1).map((b) => b[0])
        const old = load(); save({ best: Math.max(old.best || 0, Math.round(x.score)), earned: [...new Set([...(old.earned || []), ...earned])] })
        setSummary({ ...x, avg: x.n ? x.sumRisk / x.n : 0, earned, at: new Date() })
      }
      push('🏁', 'Session ended', 'ok')
    }
    p.running = running
    if (!running || !tel?.risk) { setSnap((o) => ({ ...o, ...m.current, best: load().best || 0, earned: load().earned || [] })); return }

    const t = tel.t || Date.now() / 1000, dt = p.t ? Math.max(0, Math.min(1, t - p.t)) : 0; p.t = t
    const x = m.current, sg = tel.signals || {}, lvl = tel.risk.level, d = tel.details || {}
    x.driveS += dt; x.sumRisk += tel.risk.score; x.n++; x.peak = Math.max(x.peak, tel.risk.score)
    x.score = Math.max(0, Math.min(100, x.score + dt * ({ LOW: 0.15, MODERATE: -0.3, HIGH: -1, CRITICAL: -2.5 }[lvl] || 0)))

    let bad = lvl === 'HIGH' || lvl === 'CRITICAL'
    for (const [key, sig, th, icon, text, tone] of EDGES) {
      const on = act.current[key] ? (sg[sig] ?? 0) >= th - 0.15 : (sg[sig] ?? 0) >= th
      if (on && !act.current[key]) { x.counts[key]++; push(icon, text, tone) }
      act.current[key] = on
      if (on && key !== 'lane' && key !== 'close') bad = true
    }
    if (lvl !== p.lvl) {
      if (lvl === 'HIGH') { x.counts.high++; push('⚠️', 'Risk level HIGH', 'warn') }
      if (lvl === 'CRITICAL') { x.counts.critical++; x.score = Math.max(0, x.score - 2); push('🚨', 'Risk level CRITICAL', 'bad') }
      if (lvl === 'LOW' && (p.lvl === 'HIGH' || p.lvl === 'CRITICAL')) push('✅', 'Back to safe driving', 'ok')
      p.lvl = lvl
    }
    x.streak = bad ? 0 : x.streak + dt; x.bestStreak = Math.max(x.bestStreak, x.streak)

    // fatigue index (heuristic): grows with time and drowsiness, +6 per yawn, recovers slowly when alert
    x.fatigue += dt * (0.15 + (sg.drowsiness || 0) * 3.5)
    if (d.yawning && !p.yawn) { x.fatigue += 6; push('🥱', 'Yawn detected', 'warn') }
    p.yawn = !!d.yawning
    if ((sg.drowsiness || 0) < 0.1) x.fatigue = Math.max(0, x.fatigue - dt * 0.05)
    x.fatigue = Math.min(100, x.fatigue)
    if (x.fatigue >= 65 && !p.fat) { p.fat = true; x.fatigueAlert++; push('☕', 'Fatigue high: take a break', 'bad') }
    if (x.fatigue < 55) p.fat = false

    const ge = tel.gesture?.event
    if (ge && ge.id !== p.evt) { p.evt = ge.id; if (!x.gestures.includes(ge.name)) x.gestures.push(ge.name); push(ge.icon, `${ge.label}: ${ge.action}`, ge.name === 'wave' ? 'bad' : 'ok') }

    const old = load(), earned = BADGES.filter((b) => b[4](x) >= 1).map((b) => b[0])
    if (earned.some((e) => !(old.earned || []).includes(e))) {
      const fresh_ = earned.filter((e) => !(old.earned || []).includes(e))
      fresh_.forEach((e) => { const b = BADGES.find((q) => q[0] === e); push(b[1], `Badge unlocked: ${b[2]}`, 'ok') })
      save({ ...old, earned: [...new Set([...(old.earned || []), ...earned])] })
    }
    setSnap({ ...x, counts: { ...x.counts }, gestures: [...x.gestures], events: x.events, best: Math.max(load().best || 0, Math.round(x.score)), earned: load().earned || [] })
  }, [tel, running])

  return { stats: snap, summary, dismiss: () => setSummary(null) }
}
