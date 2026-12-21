import React, { useEffect, useRef, useState } from 'react'

export default function CameraCapture({ onCapture, onClose }) {
  const v = useRef(null), stream = useRef(null), [err, setErr] = useState('')
  useEffect(() => {
    navigator.mediaDevices?.getUserMedia({ video: { facingMode: 'environment', width: { ideal: 1920 } } })
      .then((s) => { stream.current = s; v.current.srcObject = s; v.current.play() })
      .catch(() => setErr('Camera unavailable. If a DriveGuard driving session is running, stop it first (it uses the webcam), or upload a file instead.'))
    return () => stream.current?.getTracks().forEach((t) => t.stop())
  }, [])
  const snap = () => {
    const el = v.current, c = document.createElement('canvas')
    c.width = el.videoWidth; c.height = el.videoHeight; c.getContext('2d').drawImage(el, 0, 0)
    onCapture(c.toDataURL('image/jpeg', 0.9))
  }
  return (
    <div className="modal" onClick={onClose}>
      <div className="modal-box card" onClick={(e) => e.stopPropagation()}>
        <h2>Take a photo</h2>
        {err ? <p className="form-err">{err}</p> : <video ref={v} playsInline muted />}
        <div className="row"><button onClick={snap} disabled={!!err}>📸 Capture</button><button className="ghost" onClick={onClose}>Cancel</button></div>
      </div>
    </div>
  )
}
