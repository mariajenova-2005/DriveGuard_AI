import { API, LOCAL } from './api'
// Hand gestures in the browser (port of computer_vision/gesture.py): classify 21 landmarks, debounce, detect waves.
import { FilesetResolver, HandLandmarker } from '@mediapipe/tasks-vision'

export const HAND_LINKS = [[0, 1], [1, 2], [2, 3], [3, 4], [0, 5], [5, 6], [6, 7], [7, 8], [5, 9], [9, 10], [10, 11], [11, 12], [9, 13], [13, 14], [14, 15], [15, 16], [13, 17], [17, 18], [18, 19], [19, 20], [0, 17]]
export const GESTURE_LABEL = { thumbs_up: '👍 Thumbs up', open_palm: '✋ Open palm', wave: '👋 Wave', one_finger: '☝️ One finger', two_fingers: '✌️ Two fingers', pinch: '🤏 Pinch' }
const d = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1])

export function fingerStates(lm) {
  const size = Math.max(1e-6, d(lm[0], lm[9])), e = {}
  for (const [n, mcp, tip] of [['index', 5, 8], ['middle', 9, 12], ['ring', 13, 16], ['pinky', 17, 20]]) e[n] = d(lm[tip], lm[0]) > 1.4 * d(lm[mcp], lm[0])
  e.thumb = d(lm[4], lm[5]) > 0.85 * size && d(lm[4], lm[17]) > d(lm[3], lm[17])
  return [e, size]
}

export function classify(lm) {
  const [e, size] = fingerStates(lm), four = [e.index, e.middle, e.ring, e.pinky]
  if (d(lm[4], lm[8]) < 0.25 * size && (e.middle || e.ring || e.pinky)) return 'pinch'
  if (e.thumb && !four.some(Boolean) && lm[4][1] < lm[5][1] - 0.3 * size && lm[4][1] < lm[0][1] - 0.5 * size) return 'thumbs_up'
  if (four.every(Boolean)) return 'open_palm'
  if (e.index && e.middle && !e.ring && !e.pinky) return 'two_fingers'
  if (e.index && !e.middle && !e.ring && !e.pinky) return 'one_finger'
  return null
}

export class GestureTracker {
  constructor(onFire) { this.onFire = onFire; this.HOLD = 0.3; this.COOL = 1.5; this.reset() }
  reset() { this.votes = []; this.cur = null; this.since = 0; this.fired = false; this.xs = []; this.cool = 0; this.current = null; this.progress = 0; this.fingers = []; this.hand = false }
  update(t, lm, aspect = 1) {
    let raw = null
    this.hand = !!lm
    if (lm) {
      lm = lm.map((p) => [p[0] * aspect, p[1]])
      raw = classify(lm)
      const [e] = fingerStates(lm); this.fingers = ['thumb', 'index', 'middle', 'ring', 'pinky'].map((k) => !!e[k])
      this.xs.push([t, lm[0][0]])
    } else this.xs = []
    this.xs = this.xs.filter(([ts]) => t - ts <= 1.4)
    this.votes.push(raw); if (this.votes.length > 6) this.votes.shift()
    const counts = {}; this.votes.forEach((v) => { counts[v] = (counts[v] || 0) + 1 })
    let top = null, n = 0
    for (const k of Object.keys(counts)) if (counts[k] > n) { n = counts[k]; top = k === 'null' ? null : k }
    const g = n >= Math.min(4, this.votes.length) ? top : null
    this.current = g
    if (g === 'open_palm' && this.isWave()) { this.xs = []; this.cur = null; return this.fire('wave', t) }
    if (g !== this.cur) { this.cur = g; this.since = t; this.fired = false }
    this.progress = g === null || this.fired ? 0 : Math.min(1, (t - this.since) / this.HOLD)
    if (g && !this.fired && t - this.since >= this.HOLD) {
      if (g === 'open_palm' && this.xRange(0.6, t) > 0.07) return       // moving hand: might be a wave
      this.fired = true; this.fire(g, t)
    }
  }
  xRange(win, t) { const xs = this.xs.filter(([ts]) => t - ts <= win).map((q) => q[1]); return xs.length ? Math.max(...xs) - Math.min(...xs) : 0 }
  isWave() {
    const xs = this.xs.map((q) => q[1])
    if (xs.length < 8 || Math.max(...xs) - Math.min(...xs) < 0.08) return false
    let rev = 0, last = 0, anchor = xs[0]
    for (const x of xs.slice(1)) {
      if (Math.abs(x - anchor) < 0.035) continue
      const dir = x > anchor ? 1 : -1
      if (last && dir !== last) rev++
      last = dir; anchor = x
    }
    return rev >= 2
  }
  fire(name, t) { if (t < this.cool) return; this.cool = t + this.COOL; this.onFire(name) }
}

export async function loadHandEngine() {
  const fileset = await FilesetResolver.forVisionTasks('/mediapipe/wasm')
  let lastErr
  for (const delegate of ['GPU', 'CPU']) {
    try {
      const hl = await HandLandmarker.createFromOptions(fileset, { baseOptions: { modelAssetPath: LOCAL ? '/models/hand_landmarker.task' : API + '/api/models/hand_landmarker.task', delegate }, runningMode: 'VIDEO', numHands: 1,
        minHandDetectionConfidence: 0.35, minHandPresenceConfidence: 0.35, minTrackingConfidence: 0.35 })
      return (video, t) => { const r = hl.detectForVideo(video, t); return r.landmarks?.[0] ? r.landmarks[0].map((p) => [p.x, p.y]) : null }
    } catch (e) { lastErr = e }
  }
  throw lastErr
}
