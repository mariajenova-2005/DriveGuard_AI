import React, { useEffect, useRef, useState } from 'react'
import axios from 'axios'
import { loadFaceEngine } from '../lib/faceEngine'
import { measure } from '../lib/faceEngine'
import { GESTURE_LABEL, GestureTracker, HAND_LINKS, loadHandEngine } from '../lib/gesture'

const CAM_ERRORS = {
  NotAllowedError: 'Camera permission was denied. Click the 🔒 / camera icon in the address bar, choose “Allow”, then press Start session again.',
  NotFoundError: 'No camera was found on this computer.',
  NotReadableError: 'The camera is being used by another program (Zoom, Teams, Windows Camera, another browser tab). Close it and press Start session again.',
  OverconstrainedError: 'This camera does not support the requested resolution.',
}

// Webcam + face landmarks + hand gestures, all in the browser. Measurements (EAR, MAR, head pose) go to the server,
// which runs the drowsiness / distraction / risk pipeline and returns telemetry for the whole dashboard.
export default function BrowserLab({ tel }) {
  const vid = useRef(null), cv = useRef(null), graph = useRef(null), telRef = useRef(tel)
  const [phase, setPhase] = useState('starting'), [msg, setMsg] = useState('Asking the browser for your camera …'), [err, setErr] = useState('')
  const [info, setInfo] = useState({ engine: '', fps: 0, hands: false, hand: false, fingers: [], gesture: null, progress: 0, lastEvt: '' })
  telRef.current = tel

  useEffect(() => {
    let stop = false, stream, raf, faceEng, handFn, busy = false, lastPost = 0, frames = 0, fpsT = performance.now(), fps = 0, inflight = false
    const buf = []                                            // recent EAR values for the live graph
    const tracker = new GestureTracker((name) => {
      axios.post(`/api/gesture/${name}`).catch(() => {})
      setInfo((i) => ({ ...i, lastEvt: GESTURE_LABEL[name] || name }))
    })

    const boot = async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: 'user' }, audio: false })
      } catch (e) { setErr(CAM_ERRORS[e.name] || `Camera error: ${e.name} ${e.message}`); setPhase('error'); return }
      if (stop) { stream.getTracks().forEach((t) => t.stop()); return }
      const v = vid.current; v.srcObject = stream; await v.play().catch(() => {})
      setPhase('loading'); setMsg('Camera on. Loading face tracker …')
      try { faceEng = await loadFaceEngine((m) => !stop && setMsg(m)) } catch (e) { setErr(`Face tracker could not load: ${e.message || e}`); setPhase('error'); return }
      loadHandEngine().then((f) => { handFn = f; setInfo((i) => ({ ...i, hands: true })) }).catch((e) => console.warn('hand tracker off', e))
      setPhase('running'); setInfo((i) => ({ ...i, engine: faceEng.name }))
      loop()
    }

    const draw = (pts, m, hand) => {
      const c = cv.current, v = vid.current; if (!c || !v) return
      const W = v.videoWidth, H = v.videoHeight
      if (c.width !== W) { c.width = W; c.height = H }
      const x = c.getContext('2d'); x.clearRect(0, 0, W, H)
      const det = telRef.current?.details || {}
      if (pts) {
        const closed = (det.eye_closed_s || 0) > 0.12 || (det.ear_threshold != null && m.ear < det.ear_threshold)
        x.fillStyle = 'rgba(255,200,100,.85)'
        const big = pts.length < 100 ? 2.4 : 1.3
        for (const p of pts) { x.beginPath(); x.arc(p.x * W, p.y * H, big, 0, 7); x.fill() }
        const line = (idx, col, w = 2, close = true) => { x.strokeStyle = col; x.lineWidth = w; x.beginPath(); idx.forEach((i, k) => (k ? x.lineTo(pts[i].x * W, pts[i].y * H) : x.moveTo(pts[i].x * W, pts[i].y * H))); if (close) x.closePath(); x.stroke() }
        const map = faceEng.map, col = closed ? '#ff4d6d' : '#4ade80'
        line(map.rEye, col, 3); line(map.lEye, col, 3); line(map.lips, m.mar > 0.6 ? '#fbbf24' : '#f0abfc', 2); line(map.oval, 'rgba(192,132,252,.7)', 1.5, pts.length > 100)
      }
      if (hand) {
        x.strokeStyle = '#f472b6'; x.lineWidth = 3
        for (const [a, b] of HAND_LINKS) { x.beginPath(); x.moveTo(hand[a][0] * W, hand[a][1] * H); x.lineTo(hand[b][0] * W, hand[b][1] * H); x.stroke() }
        x.fillStyle = '#fff'; for (const p of hand) { x.beginPath(); x.arc(p[0] * W, p[1] * H, 3.5, 0, 7); x.fill() }
      }
    }

    const drawGraph = () => {
      const g = graph.current; if (!g) return
      const x = g.getContext('2d'), W = g.width, H = g.height, det = telRef.current?.details || {}
      x.clearRect(0, 0, W, H)
      const max = 0.5, y = (e) => H - Math.min(1, Math.max(0, e / max)) * H
      if (det.ear_threshold) { x.strokeStyle = '#f43f5e'; x.setLineDash([5, 4]); x.beginPath(); x.moveTo(0, y(det.ear_threshold)); x.lineTo(W, y(det.ear_threshold)); x.stroke(); x.setLineDash([]) }
      if (det.baseline_ear) { x.strokeStyle = 'rgba(74,222,128,.6)'; x.beginPath(); x.moveTo(0, y(det.baseline_ear)); x.lineTo(W, y(det.baseline_ear)); x.stroke() }
      x.strokeStyle = '#c084fc'; x.lineWidth = 2; x.beginPath()
      buf.forEach((e, i) => { const px = (i / 149) * W; i ? x.lineTo(px, y(e)) : x.moveTo(px, y(e)) }); x.stroke()
    }

    const loop = async () => {
      if (stop) return
      raf = requestAnimationFrame(loop)
      const v = vid.current
      if (busy || !v || v.readyState < 2 || !v.videoWidth) return
      busy = true
      try {
        const now = performance.now(), t = now / 1000, W = v.videoWidth, H = v.videoHeight
        const pts = await faceEng.detect(v, now)
        const m = pts ? measure(pts, W, H, faceEng.map) : null
        let hand = null
        if (handFn && frames % 2 === 0) { try { hand = handFn(v, now) } catch { hand = null }; tracker.update(t, hand, W / H) }
        else if (handFn) hand = tracker.lastLm || null
        tracker.lastLm = hand
        draw(pts, m, hand)
        if (m) { buf.push(m.ear); if (buf.length > 150) buf.shift() }
        drawGraph()
        frames++
        if (now - fpsT > 1000) { fps = (frames * 1000) / (now - fpsT); frames = 0; fpsT = now; setInfo((i) => ({ ...i, fps: Math.round(fps), hand: tracker.hand, fingers: tracker.fingers, gesture: tracker.current, progress: tracker.progress })) }
        if (!inflight && now - lastPost > 60) {
          lastPost = now; inflight = true
          const r = (x, k = 4) => (x == null ? null : +x.toFixed(k))
          axios.post('/api/browser/obs', m ? { present: true, ear: r(m.ear), mar: r(m.mar), yaw: r(m.yaw, 1), pitch: r(m.pitch, 1), roll: r(m.roll, 1), engine: faceEng.name } : { present: false, engine: faceEng.name })
            .catch(() => {}).finally(() => { inflight = false })
        }
      } catch (e) { console.warn(e) } finally { busy = false }
    }
    boot()
    return () => { stop = true; cancelAnimationFrame(raf); stream?.getTracks().forEach((t) => t.stop()) }
  }, [])

  const det = tel?.details || {}, drowsy = (tel?.signals?.drowsiness ?? 0) >= 0.5, closing = (det.eye_closed_s || 0) > 0.4
  const calib = det.calibrating
  return (
    <div className="lab">
      <div className={`lab-view ${drowsy ? 'drowsy' : ''}`}>
        <div className="mirror"><video ref={vid} playsInline muted /><canvas ref={cv} /></div>
        {phase !== 'running' && (
          <div className={`lab-overlay ${phase}`}>
            {phase === 'error' ? <><b>⚠ Webcam problem</b><p>{err}</p></> : <><div className="spin" /><p>{msg}</p></>}
          </div>
        )}
        {phase === 'running' && calib && <div className="calib"><b>Calibrating to your face</b><span>Look straight at the screen, eyes open, relax</span></div>}
        {phase === 'running' && !calib && <div className={`lab-badge ${drowsy ? 'bad' : closing ? 'warn' : 'ok'}`}>{drowsy ? '😴 DROWSY – WAKE UP!' : closing ? '👁 eyes closing…' : det.face_present === false ? '🙈 no face' : '😃 AWAKE'}</div>}
        {phase === 'running' && <div className="lab-meta">{info.engine} · {info.fps} fps · hands {info.hands ? (info.hand ? '🖐 seen' : 'ready') : 'loading'}</div>}
        {info.gesture && <div className="lab-gesture">{GESTURE_LABEL[info.gesture]}<i style={{ width: `${info.progress * 100}%` }} /></div>}
        {info.lastEvt && <div className="lab-last">last gesture: {info.lastEvt}</div>}
      </div>
      <div className="lab-stats">
        <div className="lab-graph"><span>Eye openness (EAR) live <em>— closed below the red line</em></span><canvas ref={graph} width="300" height="64" /></div>
        <ul className="lab-chips">
          <li><span>EAR</span><b>{det.ear ?? '–'}</b></li><li><span>Your open EAR</span><b>{det.baseline_ear ?? '–'}</b></li>
          <li><span>Eyes closed</span><b>{(det.eye_closed_s ?? 0).toFixed(1)} s</b></li><li><span>PERCLOS</span><b>{Math.round((det.perclos ?? 0) * 100)}%</b></li>
          <li><span>Blinks / min</span><b>{det.blinks_per_min ?? 0}</b></li><li><span>Micro-sleeps</span><b>{det.microsleeps ?? 0}</b></li>
          <li><span>Yawns / min</span><b>{det.yawns_60s ?? 0}</b></li><li><span>Head turn</span><b>{det.yaw ?? 0}°</b></li>
        </ul>
        <p className="muted lab-tip">Tip: sit 40–70 cm away, face a light (no window behind you), remove sun-glasses. Close your eyes for 2 s to test the drowsiness alarm.</p>
      </div>
    </div>
  )
}
