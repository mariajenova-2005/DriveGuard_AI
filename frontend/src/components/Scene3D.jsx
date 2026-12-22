import React, { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import Hero from './Hero'
import HeadTwin from './HeadTwin'

const RISK = { LOW: 0x8b5cf6, MODERATE: 0xfbbf24, HIGH: 0xfb923c, CRITICAL: 0xf43f5e }
const LANE = 1.9          // half lane width in scene units; lane offset +-1 = touching the lane line

function box(w, h, d, mat) { return new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat) }

function makeCar(bodyColor, tail) {
  const g = new THREE.Group()
  const paint = new THREE.MeshStandardMaterial({ color: bodyColor, metalness: 0.7, roughness: 0.25 })
  const glass = new THREE.MeshStandardMaterial({ color: 0x1b1033, metalness: 0.9, roughness: 0.08 })
  const body = box(1.8, 0.55, 3.9, paint); body.position.y = 0.6
  const hood = box(1.7, 0.25, 1.2, paint); hood.position.set(0, 0.95, -1.2)
  const cab = box(1.5, 0.5, 1.9, glass); cab.position.set(0, 1.12, 0.25)
  g.add(body, hood, cab)
  const wheelGeo = new THREE.CylinderGeometry(0.38, 0.38, 0.3, 20)
  const tyre = new THREE.MeshStandardMaterial({ color: 0x0a0a0f, roughness: 0.9 })
  g.userData.wheels = []
  for (const [x, z] of [[-0.95, -1.2], [0.95, -1.2], [-0.95, 1.25], [0.95, 1.25]]) {
    const w = new THREE.Mesh(wheelGeo, tyre); w.rotation.z = Math.PI / 2; w.position.set(x, 0.38, z)
    g.add(w); g.userData.wheels.push(w)
  }
  const red = new THREE.MeshBasicMaterial({ color: 0xff2a4d })
  const white = new THREE.MeshBasicMaterial({ color: 0xfff8d6 })
  for (const x of [-0.65, 0.65]) {
    const t = box(0.4, 0.14, 0.06, red); t.position.set(x, 0.72, 1.96); g.add(t)
    if (!tail) { const h = box(0.4, 0.16, 0.06, white); h.position.set(x, 0.72, -1.96); g.add(h) }
  }
  // hazard lights (shown in emergency mode)
  const hz = new THREE.MeshBasicMaterial({ color: 0xff9a00 })
  g.userData.hazards = []
  for (const [x, z] of [[-0.95, -1.9], [0.95, -1.9], [-0.95, 1.9], [0.95, 1.9]]) {
    const s = new THREE.Mesh(new THREE.SphereGeometry(0.16, 12, 12), hz); s.position.set(x, 0.75, z); s.visible = false
    g.add(s); g.userData.hazards.push(s)
  }
  return g
}

export default function Scene3D({ tel, running, level, user }) {
  const mount = useRef(null), live = useRef({ tel, running, level })
  const [failed, setFailed] = useState(false)
  live.current = { tel, running, level }

  useEffect(() => {
    const el = mount.current
    let renderer
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: 'high-performance' })
    } catch { setFailed(true); return }
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2))
    el.appendChild(renderer.domElement)

    const scene = new THREE.Scene()
    scene.background = new THREE.Color(0x12071f)
    scene.fog = new THREE.Fog(0x12071f, 25, 150)
    const camera = new THREE.PerspectiveCamera(58, 1, 0.1, 400)

    scene.add(new THREE.HemisphereLight(0xc4b5fd, 0x1e1b4b, 0.9))
    const sun = new THREE.DirectionalLight(0xe9d5ff, 1.1); sun.position.set(-6, 12, 8); scene.add(sun)
    const glow = new THREE.PointLight(RISK.LOW, 30, 14); glow.position.set(0, 2, -1); scene.add(glow)

    // ground grid + road
    const grid = new THREE.GridHelper(400, 100, RISK.LOW, RISK.LOW)
    grid.material.transparent = true; grid.material.opacity = 0.22; grid.position.y = -0.02; scene.add(grid)
    const road = new THREE.Mesh(new THREE.PlaneGeometry(7.6, 420), new THREE.MeshStandardMaterial({ color: 0x15102b, roughness: 0.55, metalness: 0.4 }))
    road.rotation.x = -Math.PI / 2; road.position.z = -150; scene.add(road)
    const edgeMat = new THREE.MeshBasicMaterial({ color: RISK.LOW })
    for (const x of [-3.7, 3.7]) { const e = box(0.12, 0.05, 420, edgeMat); e.position.set(x, 0.03, -150); scene.add(e) }

    // scrolling objects: lane dashes, lamp posts, neon buildings
    const scrollers = []
    const dashMat = new THREE.MeshBasicMaterial({ color: 0xf5d0fe })
    const SPAN = 200
    for (const x of [-LANE, LANE]) for (let i = 0; i < 26; i++) {
      const d = box(0.14, 0.04, 3.2, dashMat); d.position.set(x, 0.04, -i * 8 + 12); scene.add(d); scrollers.push(d)
    }
    const lampMat = new THREE.MeshBasicMaterial({ color: 0xe9d5ff })
    const poleMat = new THREE.MeshStandardMaterial({ color: 0x3b2a66 })
    for (let i = 0; i < 14; i++) for (const s of [-1, 1]) {
      const p = new THREE.Group()
      const pole = box(0.12, 4.6, 0.12, poleMat); pole.position.y = 2.3
      const lamp = new THREE.Mesh(new THREE.SphereGeometry(0.28, 12, 12), lampMat); lamp.position.set(-s * 0.5, 4.7, 0)
      p.add(pole, lamp); p.position.set(s * 5.2, 0, -i * 16 + 10); scene.add(p); scrollers.push(p)
    }
    const bMat = new THREE.MeshStandardMaterial({ color: 0x1a1236, roughness: 0.6, metalness: 0.3 })
    const bEdge = new THREE.LineBasicMaterial({ color: 0xa855f7, transparent: true, opacity: 0.8 })
    for (let i = 0; i < 40; i++) {
      const w = 2 + Math.random() * 4, h = 3 + Math.random() * 16, d = 2 + Math.random() * 4
      const b = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), bMat); b.position.y = h / 2
      b.add(new THREE.LineSegments(new THREE.EdgesGeometry(b.geometry), bEdge))
      const side = i % 2 ? 1 : -1
      b.position.set(side * (9 + Math.random() * 22), h / 2, -(i / 40) * SPAN + 10); scene.add(b); scrollers.push(b)
    }
    // stars
    const sp = new Float32Array(600)
    for (let i = 0; i < 200; i++) { sp[i * 3] = (Math.random() - 0.5) * 300; sp[i * 3 + 1] = 20 + Math.random() * 80; sp[i * 3 + 2] = -Math.random() * 250 }
    const sg = new THREE.BufferGeometry(); sg.setAttribute('position', new THREE.BufferAttribute(sp, 3))
    scene.add(new THREE.Points(sg, new THREE.PointsMaterial({ color: 0xffffff, size: 0.5, sizeAttenuation: true, fog: false })))

    // cars
    const ego = makeCar(0xa855f7, false); scene.add(ego)
    const lead = makeCar(0x38bdf8, true); lead.rotation.y = 0; lead.visible = false; scene.add(lead)
    // warning rings
    const rings = [0, 1, 2].map((i) => {
      const r = new THREE.Mesh(new THREE.TorusGeometry(1.6, 0.045, 8, 48), new THREE.MeshBasicMaterial({ color: RISK.CRITICAL, transparent: true, opacity: 0 }))
      r.rotation.x = Math.PI / 2; r.position.y = 0.1; r.userData.phase = i / 3; scene.add(r); return r
    })
    // forward "beam" shows the lane the car is supposed to hold
    const beam = new THREE.Mesh(new THREE.PlaneGeometry(LANE * 2, 60), new THREE.MeshBasicMaterial({ color: RISK.LOW, transparent: true, opacity: 0.07, side: THREE.DoubleSide }))
    beam.rotation.x = -Math.PI / 2; beam.position.set(0, 0.05, -30); scene.add(beam)

    const size = () => {
      const w = el.clientWidth || 800, h = el.clientHeight || 360
      renderer.setSize(w, h, false); renderer.domElement.style.width = '100%'; renderer.domElement.style.height = '100%'
      camera.aspect = w / h; camera.updateProjectionMatrix()
    }
    size()
    const ro = new ResizeObserver(size); ro.observe(el)

    const col = new THREE.Color(RISK.LOW), target = new THREE.Color()
    let egoX = 0, leadZ = -40, raf, last = performance.now(), T = 0, visible = true, shake = 0
    const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting }); io.observe(el)

    const loop = (now) => {
      raf = requestAnimationFrame(loop)
      if (!visible) { last = now; return }
      const dt = Math.min(0.05, (now - last) / 1000); last = now; T += dt
      const { tel: t, running: run, level: lv } = live.current
      const d = t?.details || {}, sig = t?.signals || {}
      const hot = lv === 'HIGH' || lv === 'CRITICAL'

      // risk colour (smooth)
      target.set(RISK[lv] || RISK.LOW); col.lerp(target, 0.08)
      glow.color.copy(col); grid.material.color.copy(col); edgeMat.color.copy(col); beam.material.color.copy(col)
      scene.fog.color.lerp(hot ? new THREE.Color(0x2a0613) : new THREE.Color(0x12071f), 0.05); scene.background.copy(scene.fog.color)

      // motion
      const speed = run ? (d.ego_moving === false ? 8 : 26) * (1 + (sig.closing_speed || 0) * 0.3) : 5
      for (const o of scrollers) { o.position.z += speed * dt; if (o.position.z > 14) o.position.z -= SPAN }
      ego.userData.wheels.forEach((w) => { w.rotation.x -= speed * dt * 0.8 })
      lead.userData.wheels.forEach((w) => { w.rotation.x -= speed * dt * 0.6 })

      // ego car follows the REAL lane offset
      const off = run && d.lane_detected !== false ? Math.max(-1.4, Math.min(1.4, d.lane_offset || 0)) : 0
      const tx = off * LANE
      egoX += (tx - egoX) * Math.min(1, dt * 5)
      ego.position.set(egoX, 0, 0)
      ego.rotation.y = -(tx - egoX) * 0.35
      ego.rotation.z = (tx - egoX) * 0.12 + (sig.drowsiness > 0.5 ? Math.sin(T * 2) * 0.02 : 0)
      ego.position.y = Math.sin(T * 9) * 0.01 * (run ? 1 : 0)
      glow.position.set(egoX, 2, -1)

      // lead vehicle ahead at the REAL distance
      const dist = run ? d.nearest_distance_m : null
      if (dist != null && dist > 0) {
        const tz = -(4 + Math.min(dist, 60) * 0.9)
        leadZ += (tz - leadZ) * Math.min(1, dt * 4)
        lead.visible = true; lead.position.set(Math.max(-1.2, Math.min(1.2, (d.lead_offset || 0))) * LANE, 0, leadZ)
        const closeness = Math.max(0, 1 - dist / 25)
        lead.children.forEach((c) => { if (c.material?.color && c.material.type === 'MeshBasicMaterial' && c.geometry.type === 'BoxGeometry') c.material.color.setHex(closeness > 0.5 ? 0xff0033 : 0xff2a4d) })
      } else { lead.visible = false; leadZ = -40 }

      // hazards in emergency
      const emerg = !!t?.gesture?.emergency, blink = Math.floor(T * 3) % 2 === 0
      ego.userData.hazards.forEach((h) => { h.visible = emerg && blink })

      // pulsing warning rings
      rings.forEach((r) => {
        const ph = (T * 0.9 + r.userData.phase) % 1
        r.position.x = egoX; r.scale.setScalar(1 + ph * 2.6)
        r.material.opacity = hot ? (1 - ph) * 0.75 : 0; r.material.color.copy(col)
      })

      // camera: showroom orbit when idle, chase cam when driving
      shake += ((lv === 'CRITICAL' ? 0.07 : lv === 'HIGH' ? 0.03 : 0) - shake) * 0.1
      if (!run) {
        const a = T * 0.35, r = 8.5
        camera.position.set(Math.sin(a) * r, 3.2 + Math.sin(T * 0.5) * 0.4, Math.cos(a) * r)
        camera.lookAt(0, 0.9, 0)
      } else {
        camera.position.set(egoX * 0.45 + (Math.random() - 0.5) * shake, 3.3 + (Math.random() - 0.5) * shake + (sig.drowsiness > 0.5 ? Math.sin(T * 1.3) * 0.35 : 0), 8.8)
        camera.lookAt(egoX * 0.6, 1.0 + (sig.drowsiness > 0.7 ? Math.sin(T * 1.1) * 0.5 : 0), -14)
      }
      renderer.render(scene, camera)
    }
    raf = requestAnimationFrame(loop)

    return () => {
      cancelAnimationFrame(raf); ro.disconnect(); io.disconnect()
      scene.traverse((o) => { o.geometry?.dispose?.(); const m = o.material; if (m) (Array.isArray(m) ? m : [m]).forEach((x) => x.dispose?.()) })
      renderer.dispose(); renderer.domElement.remove()
    }
  }, [])

  if (failed) return <Hero level={level} running={running} />
  const sc = tel?.risk?.score ?? 0
  return (
    <section className={`scene3d lv-${(level || 'LOW').toLowerCase()}`}>
      <div className="scene-gl" ref={mount} />
      <div className="sc-label"><b>Live 3D digital twin</b><span>{running ? 'your car · lane · traffic ahead' : 'start a session to drive'}</span></div>
      <div className="sc-risk"><span className="sc-num">{Math.round(sc)}</span><span className="sc-lvl">{level}</span></div>
      <HeadTwin tel={tel} running={running} />
    </section>
  )
}
