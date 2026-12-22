import React, { useEffect, useRef } from 'react'

// Animated neon particle network; turns red when risk is HIGH/CRITICAL.
export default function Background({ level }) {
  const ref = useRef(null), lv = useRef(level)
  lv.current = level
  useEffect(() => {
    const c = ref.current, x = c.getContext('2d'); let raf, w, h
    const fit = () => { w = c.width = innerWidth; h = c.height = innerHeight }
    fit(); addEventListener('resize', fit)
    const P = Array.from({ length: 70 }, () => ({ x: Math.random() * innerWidth, y: Math.random() * innerHeight, vx: (Math.random() - .5) * .5, vy: (Math.random() - .5) * .5 }))
    const draw = () => {
      const hot = lv.current === 'HIGH' || lv.current === 'CRITICAL'
      const col = hot ? '244,63,94' : '192,132,252', k = hot ? 2.2 : 1
      x.clearRect(0, 0, w, h)
      P.forEach((p, i) => {
        p.x += p.vx * k; p.y += p.vy * k
        if (p.x < 0 || p.x > w) p.vx *= -1
        if (p.y < 0 || p.y > h) p.vy *= -1
        x.fillStyle = `rgba(${col},.8)`; x.beginPath(); x.arc(p.x, p.y, 1.8, 0, 7); x.fill()
        for (let j = i + 1; j < P.length; j++) {
          const d = Math.hypot(p.x - P[j].x, p.y - P[j].y)
          if (d < 130) { x.strokeStyle = `rgba(${col},${.25 * (1 - d / 130)})`; x.beginPath(); x.moveTo(p.x, p.y); x.lineTo(P[j].x, P[j].y); x.stroke() }
        }
      })
      raf = requestAnimationFrame(draw)
    }
    draw()
    return () => { cancelAnimationFrame(raf); removeEventListener('resize', fit) }
  }, [])
  return <canvas ref={ref} className="bg-canvas" aria-hidden="true" />
}
