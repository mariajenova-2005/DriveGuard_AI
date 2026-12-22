import { API, LOCAL } from './api'
// Face tracking in the browser. Preferred: MediaPipe FaceLandmarker (478 points, GPU). Fallback that needs no download:
// face-api.js (68 points, weights bundled in /models/faceapi). Both return the same measurements.
import { FaceLandmarker, FilesetResolver } from '@mediapipe/tasks-vision'

const MP = { rEye: [33, 160, 158, 133, 153, 144], lEye: [362, 385, 387, 263, 373, 380], mV: [[81, 178], [13, 14], [311, 402]], mH: [78, 308],
  nose: 1, sideL: 234, sideR: 454, chin: 152, eyeOutR: 33, eyeOutL: 263,
  lips: [61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95, 78],
  oval: [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109] }
const FA = { rEye: [36, 37, 38, 39, 40, 41], lEye: [42, 43, 44, 45, 46, 47], mV: [[61, 67], [62, 66], [63, 65]], mH: [60, 64],
  nose: 30, sideL: 0, sideR: 16, chin: 8, eyeOutR: 36, eyeOutL: 45,
  lips: [48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59], oval: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16] }

const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y)
const ear6 = (p, i) => (dist(p[i[1]], p[i[5]]) + dist(p[i[2]], p[i[4]])) / (2 * dist(p[i[0]], p[i[3]]) + 1e-6)

// pts: normalised {x,y}; W,H: video size -> pixel-space measurements (same formulas as the Python backend)
export function measure(pts, W, H, map) {
  const p = pts.map((q) => ({ x: q.x * W, y: q.y * H }))
  const earR = ear6(p, map.rEye), earL = ear6(p, map.lEye)
  const mar = map.mV.reduce((s, [a, b]) => s + dist(p[a], p[b]), 0) / map.mV.length / (dist(p[map.mH[0]], p[map.mH[1]]) + 1e-6)
  const half = (p[map.sideR].x - p[map.sideL].x) / 2 || 1, midX = (p[map.sideR].x + p[map.sideL].x) / 2
  const yaw = ((p[map.nose].x - midX) / half) * 60                       // + = face turned toward image right (approx. degrees)
  const eyeY = (p[map.eyeOutR].y + p[map.eyeOutL].y) / 2
  const r = (p[map.nose].y - eyeY) / (p[map.chin].y - eyeY + 1e-6)
  const pitch = (0.5 - r) * 120                                           // + = looking up (approx.; the server subtracts your neutral pose)
  const roll = (Math.atan2(p[map.eyeOutL].y - p[map.eyeOutR].y, p[map.eyeOutL].x - p[map.eyeOutR].x) * 180) / Math.PI
  return { ear: (earR + earL) / 2, earR, earL, mar, yaw, pitch, roll }
}

async function loadMediaPipe(log) {
  const fileset = await FilesetResolver.forVisionTasks('/mediapipe/wasm')
  const urls = [...(LOCAL ? [] : [API + '/api/models/face_landmarker.task']), 'https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task']
  let lastErr
  for (const url of urls) for (const delegate of ['GPU', 'CPU']) {
    try {
      log(`MediaPipe face model (${delegate}) …`)
      const lm = await FaceLandmarker.createFromOptions(fileset, { baseOptions: { modelAssetPath: url, delegate }, runningMode: 'VIDEO', numFaces: 1,
        minFaceDetectionConfidence: 0.4, minFacePresenceConfidence: 0.4, minTrackingConfidence: 0.4 })
      return {
        name: 'MediaPipe 478-point', map: MP,
        detect: (video, t) => { const r = lm.detectForVideo(video, t); return r.faceLandmarks?.[0] || null },
      }
    } catch (e) { lastErr = e }
  }
  throw lastErr
}

async function loadFaceApi(log) {
  log('Loading built-in fallback face model …')
  const faceapi = await import('@vladmandic/face-api')
  try { await faceapi.tf.setBackend('webgl') } catch { await faceapi.tf.setBackend('cpu') }
  await faceapi.tf.ready()
  await faceapi.nets.tinyFaceDetector.loadFromUri('/models/faceapi')
  await faceapi.nets.faceLandmark68Net.loadFromUri('/models/faceapi')
  const opts = new faceapi.TinyFaceDetectorOptions({ inputSize: 320, scoreThreshold: 0.35 })
  return {
    name: 'face-api 68-point (built-in)', map: FA,
    detect: async (video) => {
      const r = await faceapi.detectSingleFace(video, opts).withFaceLandmarks()
      if (!r) return null
      const W = video.videoWidth, H = video.videoHeight
      return r.landmarks.positions.map((q) => ({ x: q.x / W, y: q.y / H }))
    },
  }
}

export async function loadFaceEngine(log = () => {}) {
  try { return await loadMediaPipe(log) } catch (e) { console.warn('MediaPipe face model unavailable, using fallback:', e); log('MediaPipe model unavailable, switching to built-in fallback …') }
  return loadFaceApi(log)
}
