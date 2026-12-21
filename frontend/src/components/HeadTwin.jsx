import React, { useEffect, useRef } from 'react'
import * as THREE from 'three'

// A small 3D head that mirrors the driver: head turn (yaw/pitch), eyes closing, yawning mouth, phone near the face.
export default function HeadTwin({ tel, running }) {
  const mount = useRef(null), live = useRef({ tel, running })
  live.current = { tel, running }

  useEffect(() => {
    const el = mount.current
    let renderer
    try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true }) } catch { return }
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2)); renderer.setSize(el.clientWidth, el.clientHeight, false)
    renderer.domElement.style.cssText = 'width:100%;height:100%;display:block'
    el.appendChild(renderer.domElement)
    const scene = new THREE.Scene()
    const cam = new THREE.PerspectiveCamera(35, el.clientWidth / el.clientHeight, 0.1, 50); cam.position.set(0, 0, 6.2)
    scene.add(new THREE.AmbientLight(0xffffff, 0.8))
    const key = new THREE.DirectionalLight(0xffffff, 1.4); key.position.set(2, 3, 5); scene.add(key)
    const rim = new THREE.PointLight(0xa855f7, 30, 12); rim.position.set(-3, 1, -2); scene.add(rim)

    const head = new THREE.Group(); scene.add(head)
    const skinMat = new THREE.MeshStandardMaterial({ color: 0xd8b4fe, roughness: 0.45, metalness: 0.15, transparent: true })
    const skull = new THREE.Mesh(new THREE.SphereGeometry(1.25, 40, 40), skinMat); skull.scale.set(0.92, 1.1, 1); head.add(skull)
    const nose = new THREE.Mesh(new THREE.ConeGeometry(0.17, 0.5, 16), skinMat); nose.rotation.x = Math.PI / 2; nose.position.set(0, -0.05, 1.3); head.add(nose)
    const eyeMat = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.2 })
    const pupMat = new THREE.MeshBasicMaterial({ color: 0x2e1065 })
    const eyes = [-1, 1].map((s) => {
      const g = new THREE.Group(); g.position.set(s * 0.46, 0.3, 1.0)
      const w = new THREE.Mesh(new THREE.SphereGeometry(0.22, 20, 20), eyeMat); const p = new THREE.Mesh(new THREE.SphereGeometry(0.1, 12, 12), pupMat); p.position.z = 0.17
      g.add(w, p); head.add(g); return g
    })
    const mouth = new THREE.Mesh(new THREE.SphereGeometry(0.3, 20, 20), new THREE.MeshBasicMaterial({ color: 0x4c1d95 })); mouth.position.set(0, -0.62, 1.02); mouth.scale.set(1, 0.15, 0.4); head.add(mouth)
    const phone = new THREE.Mesh(new THREE.BoxGeometry(0.35, 0.65, 0.07), new THREE.MeshStandardMaterial({ color: 0x111827, emissive: 0x38bdf8, emissiveIntensity: 0.6 }))
    phone.position.set(1.35, 0.1, 0.9); phone.rotation.y = -0.5; phone.visible = false; head.add(phone)
    const shoulders = new THREE.Mesh(new THREE.CylinderGeometry(1.5, 2.0, 0.9, 32), new THREE.MeshStandardMaterial({ color: 0x6d28d9, roughness: 0.6 })); shoulders.position.y = -2.1; scene.add(shoulders)

    const ring = new THREE.Mesh(new THREE.TorusGeometry(1.95, 0.04, 8, 64), new THREE.MeshBasicMaterial({ color: 0xa855f7, transparent: true, opacity: 0.8 })); scene.add(ring)

    let raf, T = 0, last = performance.now(), yaw = 0, pitch = 0, blinkAt = 2
    const warn = new THREE.Color(0xf43f5e), ok = new THREE.Color(0xa855f7)
    const loop = (now) => {
      raf = requestAnimationFrame(loop)
      const dt = Math.min(0.05, (now - last) / 1000); last = now; T += dt
      const { tel: t, running: run } = live.current
      const d = t?.details || {}, s = t?.signals || {}
      const present = !run || d.face_present !== false
      const ty = run && d.yaw != null ? -THREE.MathUtils.degToRad(d.yaw) : Math.sin(T * 0.6) * 0.35
      const tp = run && d.pitch != null ? THREE.MathUtils.degToRad(d.pitch) : Math.sin(T * 0.9) * 0.1
      yaw += (ty - yaw) * Math.min(1, dt * 8); pitch += (tp - pitch) * Math.min(1, dt * 8)
      head.rotation.set(Math.max(-0.9, Math.min(0.9, pitch)), Math.max(-1.2, Math.min(1.2, yaw)), 0)
      skinMat.opacity += ((present ? 1 : 0.25) - skinMat.opacity) * 0.15

      // eyes: closed when eyes have been shut > 0.25 s; idle blink when not running
      let open = 1
      if (run) open = (d.eye_closed_s || 0) > 0.25 ? 0.08 : 1
      else { blinkAt -= dt; if (blinkAt < 0.12) open = 0.1; if (blinkAt < 0) blinkAt = 2 + Math.random() * 2 }
      eyes.forEach((e) => { e.scale.y += (open - e.scale.y) * 0.4 })
      const yawn = run ? (d.yawning ? 1 : Math.min(1, Math.max(0, ((d.mar || 0) - 0.3) * 1.6))) : 0
      mouth.scale.y += ((0.15 + yawn * 0.9) - mouth.scale.y) * 0.25
      phone.visible = run && (s.phone || 0) > 0.5
      const danger = Math.max(s.drowsiness || 0, s.distraction || 0, s.phone || 0)
      ring.material.color.copy(ok).lerp(warn, run ? danger : 0); ring.rotation.z += dt * (0.4 + danger * 3); ring.rotation.x = Math.PI / 2.6
      renderer.render(scene, cam)
    }
    raf = requestAnimationFrame(loop)
    return () => {
      cancelAnimationFrame(raf)
      scene.traverse((o) => { o.geometry?.dispose?.(); const m = o.material; if (m) (Array.isArray(m) ? m : [m]).forEach((x) => x.dispose?.()) })
      renderer.dispose(); renderer.domElement.remove()
    }
  }, [])

  return <div className="head-pip" ref={mount} title="3D driver twin: follows your head turn, eyes and yawns" />
}
