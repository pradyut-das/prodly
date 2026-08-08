import { useCallback, useEffect, useRef, useState } from 'react'
import { FaceLandmarker, FilesetResolver } from '@mediapipe/tasks-vision'

const CALIBRATION_POINTS = [
  { x: .5, y: .5 },
  { x: .14, y: .2 },
  { x: .86, y: .2 },
  { x: .14, y: .8 },
  { x: .86, y: .8 },
  { x: .5, y: .2 },
  { x: .86, y: .5 },
  { x: .5, y: .8 },
  { x: .14, y: .5 },
]
const SETTLE_MS = 550
const SAMPLE_MS = 700

const clamp = (value, min = 0, max = 1) => Math.max(min, Math.min(max, value))

function solve3(matrix, vector) {
  const rows = matrix.map((row, index) => [...row, vector[index]])

  for (let column = 0; column < 3; column += 1) {
    let pivot = column
    for (let row = column + 1; row < 3; row += 1) {
      if (Math.abs(rows[row][column]) > Math.abs(rows[pivot][column])) pivot = row
    }
    ;[rows[column], rows[pivot]] = [rows[pivot], rows[column]]
    if (Math.abs(rows[column][column]) < 1e-8) return null

    const divisor = rows[column][column]
    for (let cell = column; cell < 4; cell += 1) rows[column][cell] /= divisor

    for (let row = 0; row < 3; row += 1) {
      if (row === column) continue
      const factor = rows[row][column]
      for (let cell = column; cell < 4; cell += 1) {
        rows[row][cell] -= factor * rows[column][cell]
      }
    }
  }

  return rows.map(row => row[3])
}

function fitAxis(samples, keys, targetKey) {
  const normal = Array.from({ length: 3 }, () => Array(3).fill(0))
  const vector = Array(3).fill(0)

  for (const sample of samples) {
    const values = [1, sample.features[keys[0]], sample.features[keys[1]]]
    for (let row = 0; row < 3; row += 1) {
      vector[row] += values[row] * sample.target[targetKey]
      for (let column = 0; column < 3; column += 1) {
        normal[row][column] += values[row] * values[column]
      }
    }
  }

  // A small ridge term avoids unstable gains when the user's movement is subtle.
  normal[1][1] += .015
  normal[2][2] += .015
  return solve3(normal, vector)
}

function featuresFromLandmarks(lm) {
  const leftOuter = lm[33]
  const leftInner = lm[133]
  const rightInner = lm[362]
  const rightOuter = lm[263]
  const leftIris = lm[468] ?? lm[159]
  const rightIris = lm[473] ?? lm[386]
  const nose = lm[1]

  if (![leftOuter, leftInner, rightInner, rightOuter, leftIris, rightIris, nose].every(Boolean)) {
    return null
  }

  const eyeSpan = Math.max(.04, Math.abs(rightOuter.x - leftOuter.x))
  const eyeMidX = (leftOuter.x + rightOuter.x) / 2
  const eyeMidY = (lm[159].y + lm[386].y) / 2
  const leftWidth = Math.max(.01, Math.abs(leftInner.x - leftOuter.x))
  const rightWidth = Math.max(.01, Math.abs(rightOuter.x - rightInner.x))
  const leftCenterX = (leftOuter.x + leftInner.x) / 2
  const rightCenterX = (rightInner.x + rightOuter.x) / 2
  const leftHeight = Math.max(.006, Math.abs(lm[145].y - lm[159].y))
  const rightHeight = Math.max(.006, Math.abs(lm[374].y - lm[386].y))
  const leftCenterY = (lm[159].y + lm[145].y) / 2
  const rightCenterY = (lm[386].y + lm[374].y) / 2

  return {
    headX: (nose.x - eyeMidX) / eyeSpan,
    eyeX: ((leftIris.x - leftCenterX) / leftWidth + (rightIris.x - rightCenterX) / rightWidth) / 2,
    headY: (nose.y - eyeMidY) / eyeSpan,
    eyeY: ((leftIris.y - leftCenterY) / leftHeight + (rightIris.y - rightCenterY) / rightHeight) / 2,
  }
}

function averageFeatures(samples) {
  const keys = ['headX', 'eyeX', 'headY', 'eyeY']
  return Object.fromEntries(keys.map(key => [
    key,
    samples.reduce((sum, sample) => sum + sample[key], 0) / samples.length,
  ]))
}

export default function useFaceGaze() {
  const videoRef = useRef(null)
  const streamRef = useRef(null)
  const trackerRef = useRef(null)
  const rafRef = useRef(null)
  const lastVideoTime = useRef(-1)
  const smooth = useRef({ x: .5, y: .5 })
  const recent = useRef([])
  const calibrationMap = useRef(null)
  const calibrationRun = useRef(null)

  const [enabled, setEnabled] = useState(false)
  const [status, setStatus] = useState('off')
  const [gaze, setGaze] = useState({ x: .5, y: .5 })
  const [calibrated, setCalibrated] = useState(false)
  const [calibration, setCalibration] = useState({
    active: false,
    point: CALIBRATION_POINTS[0],
    index: 0,
    total: CALIBRATION_POINTS.length,
    progress: 0,
  })

  const startCalibration = useCallback(() => {
    if (!trackerRef.current) return
    calibrationMap.current = null
    calibrationRun.current = {
      index: 0,
      startedAt: performance.now(),
      frameSamples: [],
      pointSamples: [],
    }
    recent.current = []
    smooth.current = { x: .5, y: .5 }
    setCalibrated(false)
    setStatus('calibrating')
    setCalibration({
      active: true,
      point: CALIBRATION_POINTS[0],
      index: 0,
      total: CALIBRATION_POINTS.length,
      progress: 0,
    })
  }, [])

  const stopCamera = useCallback(() => {
    cancelAnimationFrame(rafRef.current)
    streamRef.current?.getTracks().forEach(track => track.stop())
    trackerRef.current?.close?.()
    streamRef.current = null
    trackerRef.current = null
    calibrationRun.current = null
    calibrationMap.current = null
    lastVideoTime.current = -1
    setEnabled(false)
    setCalibrated(false)
    setCalibration(current => ({ ...current, active: false, progress: 0 }))
    setStatus('off')
  }, [])

  const startCamera = useCallback(async () => {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error('Camera API unavailable. Use localhost or HTTPS.')
    }

    cancelAnimationFrame(rafRef.current)
    setStatus('requesting camera')

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: 'user',
          width: { ideal: 1280 },
          height: { ideal: 720 },
          frameRate: { ideal: 30 },
        },
        audio: false,
      })

      streamRef.current = stream
      const video = videoRef.current
      if (!video) throw new Error('Camera preview is not ready.')
      video.srcObject = stream
      await video.play()

      setStatus('loading tracker')
      const vision = await FilesetResolver.forVisionTasks(
        'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.35/wasm'
      )

      trackerRef.current = await FaceLandmarker.createFromOptions(vision, {
        baseOptions: {
          modelAssetPath:
            'https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task',
          delegate: 'GPU',
        },
        runningMode: 'VIDEO',
        numFaces: 1,
        minFaceDetectionConfidence: .65,
        minFacePresenceConfidence: .65,
        minTrackingConfidence: .65,
        outputFaceBlendshapes: false,
        outputFacialTransformationMatrixes: false,
      })

      setEnabled(true)
      startCalibration()

      const tick = () => {
        const tracker = trackerRef.current
        const currentVideo = videoRef.current
        const now = performance.now()

        if (tracker && currentVideo?.readyState >= 2 && currentVideo.currentTime !== lastVideoTime.current) {
          lastVideoTime.current = currentVideo.currentTime
          const result = tracker.detectForVideo(currentVideo, now)
          const features = result.faceLandmarks?.[0]
            ? featuresFromLandmarks(result.faceLandmarks[0])
            : null

          if (!features) {
            if (calibrationRun.current) {
              // Restart only the current point after tracking loss; never accept
              // a single reacquired frame as a complete calibration sample.
              calibrationRun.current.startedAt = now
              calibrationRun.current.frameSamples = []
              setCalibration(current => ({ ...current, progress: 0 }))
            }
            setStatus('face not found')
          } else if (calibrationRun.current) {
            setStatus('calibrating')
            const run = calibrationRun.current
            const elapsed = now - run.startedAt
            if (elapsed >= SETTLE_MS) run.frameSamples.push(features)

            const progress = clamp(elapsed / (SETTLE_MS + SAMPLE_MS))
            setCalibration(current => ({ ...current, progress }))

            if (elapsed >= SETTLE_MS + SAMPLE_MS && run.frameSamples.length) {
              run.pointSamples.push({
                target: CALIBRATION_POINTS[run.index],
                features: averageFeatures(run.frameSamples),
              })

              if (run.index === CALIBRATION_POINTS.length - 1) {
                const x = fitAxis(run.pointSamples, ['headX', 'eyeX'], 'x')
                const y = fitAxis(run.pointSamples, ['headY', 'eyeY'], 'y')
                calibrationRun.current = null

                if (x && y) {
                  calibrationMap.current = { x, y }
                  setCalibrated(true)
                  setStatus('tracking · calibrated')
                  setCalibration(current => ({ ...current, active: false, progress: 1 }))
                } else {
                  setStatus('calibration failed')
                  setCalibration(current => ({ ...current, active: false, progress: 0 }))
                }
              } else {
                run.index += 1
                run.startedAt = now
                run.frameSamples = []
                setCalibration(current => ({
                  ...current,
                  index: run.index,
                  point: CALIBRATION_POINTS[run.index],
                  progress: 0,
                }))
              }
            }
          } else if (calibrationMap.current) {
            const map = calibrationMap.current
            const raw = {
              x: clamp(map.x[0] + map.x[1] * features.headX + map.x[2] * features.eyeX),
              y: clamp(map.y[0] + map.y[1] * features.headY + map.y[2] * features.eyeY),
            }

            recent.current.push(raw)
            if (recent.current.length > 5) recent.current.shift()
            const orderedX = recent.current.map(point => point.x).sort((a, b) => a - b)
            const orderedY = recent.current.map(point => point.y).sort((a, b) => a - b)
            const filtered = {
              x: orderedX[Math.floor(orderedX.length / 2)],
              y: orderedY[Math.floor(orderedY.length / 2)],
            }
            const distance = Math.hypot(filtered.x - smooth.current.x, filtered.y - smooth.current.y)
            const alpha = clamp(.1 + distance * .9, .1, .42)

            if (distance > .004) {
              smooth.current.x += (filtered.x - smooth.current.x) * alpha
              smooth.current.y += (filtered.y - smooth.current.y) * alpha
              setGaze({ ...smooth.current })
            }
            setStatus('tracking · calibrated')
          }
        }

        rafRef.current = requestAnimationFrame(tick)
      }

      tick()
    } catch (error) {
      streamRef.current?.getTracks().forEach(track => track.stop())
      streamRef.current = null
      trackerRef.current = null
      setEnabled(false)
      setStatus('off')
      throw error
    }
  }, [startCalibration])

  useEffect(() => () => stopCamera(), [stopCamera])

  return {
    videoRef,
    enabled,
    status,
    gaze,
    calibrated,
    calibration,
    startCamera,
    stopCamera,
    startCalibration,
  }
}
