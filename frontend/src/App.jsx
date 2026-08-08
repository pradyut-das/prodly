import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import AudienceScene from './AudienceScene'
import useFaceGaze from './useFaceGaze'
import useSpeechTranscription from './useSpeechTranscription'
import {
  getAudienceVoiceProfile,
  isMayaSpeechReady,
  playMayaSpeech,
  prefetchMayaSpeech,
  primeMayaAudio,
} from './mayaAudio'
import { debug, getRun, sendAnswer, shotUrl, startRun } from './chorusApi'

const POLL_MS = 1200
const LOG_MIN_SHOW_MS = 3000 // every line stays up at least this long

export default function App() {
  const {
    videoRef,
    enabled: cameraEnabled,
    status: cameraStatus,
    gaze: cameraGaze,
    calibrated,
    calibration,
    startCamera,
    stopCamera,
    startCalibration,
  } = useFaceGaze()
  const {
    supported: transcriptionSupported,
    transcript,
    listening,
    error: transcriptionError,
    start: startTranscription,
    stop: stopTranscription,
    clear: clearTranscript,
  } = useSpeechTranscription()

  const [mode, setMode] = useState(null) // camera | mouse
  const [mouseGaze, setMouseGaze] = useState({ x:.5, y:.5 })
  const [form, setForm] = useState({
    url: 'https://news.ycombinator.com',
    population: 8,
    rounds: 5,
    fixture: false,
  })

  const [runId, setRunId] = useState(null)
  const [run, setRun] = useState(null)
  const [activeQuestionId, setActiveQuestionId] = useState(null)
  const [phase, setPhase] = useState('idle') // idle | walking | asking
  const [speaking, setSpeaking] = useState(false)
  const [audioStatus, setAudioStatus] = useState('Maya ready')
  const [error, setError] = useState('')
  const [answer, setAnswer] = useState('')
  const [sending, setSending] = useState(false)
  const [dwell, setDwell] = useState(0)
  const [hoveredId, setHoveredId] = useState(null)
  const [openPerson, setOpenPerson] = useState(null)
  const [logFeed, setLogFeed] = useState([])

  const screenPositions = useRef(new Map())
  const lastFrame = useRef(performance.now())
  const dwellRef = useRef({ id:null, time:0 })
  const approachTimer = useRef(null)
  const audioPlayback = useRef(null)
  const logQueue = useRef([])
  const seenLogIds = useRef(new Set())
  const lastReveal = useRef(0)

  const gaze = mode === 'camera' ? cameraGaze : mouseGaze
  const gazeReady = mode === 'mouse' || (mode === 'camera' && calibrated)

  const pending = run?.pending ?? []
  const report = run?.report ?? null
  const finished = run?.status === 'done'
  const activeQuestion = pending.find(q => q.id === activeQuestionId) || null
  const activeId = activeQuestion ? activeQuestion.seat : null

  // Polling hands back fresh objects every tick. Speech must key off stable
  // primitives, or every poll would restart the clip from the first word.
  const activeText = activeQuestion?.question ?? ''
  const activeName = activeQuestion?.name ?? ''
  const activeSeat = activeQuestion?.seat ?? 0
  const pendingSignature = pending.map(q => q.id).join('|')

  // Seats with a hand up are exactly the agents the swarm is blocked on.
  const raisedIds = useMemo(
    () => new Set(pending.filter(q => q.id !== activeQuestionId).map(q => q.seat)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [pendingSignature, activeQuestionId]
  )

  const popups = useMemo(() => {
    const map = new Map()
    if (!report) return map
    for (const person of report.people) {
      map.set(person.seat, {
        name: person.name,
        text: person.main_concern,
        count: person.concerns.length,
        tone: person.concerns.length ? 'bad' : 'ok',
      })
    }
    return map
  }, [report])

  const onScreenPosition = useCallback((id, pos) => {
    screenPositions.current.set(id, pos)
  }, [])

  // ---- run lifecycle -------------------------------------------------------

  async function launch(chosenMode) {
    setError('')
    primeMayaAudio().catch(() => {})
    try {
      if (chosenMode === 'camera') {
        setMode('camera')
        await startCamera()
      } else {
        stopCamera()
        setMode('mouse')
        setMouseGaze({ x:.5, y:.5 })
      }
      const started = await startRun({
        url: form.url,
        population: Number(form.population) || 8,
        rounds: Number(form.rounds) || 5,
        fixture: form.fixture,
      })
      debug('run started', started.run_id, form)
      setRunId(started.run_id)
    } catch (e) {
      console.error(e)
      setMode(null)
      setError(e?.message || 'Could not start the swarm. Is the API running on :8000?')
    }
  }

  useEffect(() => {
    if (!runId) return
    let cancelled = false
    let timer

    const poll = async () => {
      try {
        const state = await getRun(runId)
        if (cancelled) return
        debug(
          'poll', state.status,
          'round', `${state.round}/${state.total_rounds}`,
          'pending', state.pending.length,
          'roster', state.roster.length,
          'log', state.log?.length ?? 0,
          state.action || '',
          state.error || ''
        )
        setRun(state)
        if (state.status === 'error') setError(state.error || 'The swarm failed.')
        if (state.status !== 'done') timer = setTimeout(poll, POLL_MS)
      } catch (e) {
        if (cancelled) return
        setError(e.message)
        timer = setTimeout(poll, POLL_MS * 2)
      }
    }

    poll()
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [runId])

  // Live feed of what the room is doing. New lines queue up; one is revealed at
  // a time so nothing is replaced before it has been readable for 3 seconds.
  useEffect(() => {
    for (const entry of run?.log ?? []) {
      if (seenLogIds.current.has(entry.id)) continue
      seenLogIds.current.add(entry.id)
      logQueue.current.push(entry)
    }
    if (logQueue.current.length > 60) {
      logQueue.current = logQueue.current.slice(-60)
    }
  }, [run])

  useEffect(() => {
    const timer = setInterval(() => {
      if (!logQueue.current.length) return
      const now = performance.now()
      if (now - lastReveal.current < LOG_MIN_SHOW_MS) return
      lastReveal.current = now
      const next = logQueue.current.shift()
      setLogFeed(feed => [next, ...feed].slice(0, 7))
    }, 200)
    return () => clearInterval(timer)
  }, [])

  // Every raised hand has its line fetched the instant it goes up, so calling
  // on anybody starts talking immediately.
  useEffect(() => {
    if (!pending.length) return
    let cancelled = false
    setAudioStatus(pending.length === 1 ? 'Preparing voice' : `Preparing ${pending.length} voices`)
    Promise.allSettled(
      pending.map(question =>
        prefetchMayaSpeech({
          text: question.question,
          profile: getAudienceVoiceProfile(question.seat),
        })
      )
    ).then(results => {
      if (cancelled) return
      const ready = results.filter(result => result.status === 'fulfilled').length
      setAudioStatus(ready ? `${ready} voice${ready > 1 ? 's' : ''} ready` : 'Browser voice fallback')
    })
    return () => { cancelled = true }
    // Keyed by which hands are up, not by the freshly-parsed poll response.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingSignature])

  // A question that has been answered elsewhere must not keep the stage.
  useEffect(() => {
    if (activeQuestionId && !pending.some(q => q.id === activeQuestionId)) {
      setActiveQuestionId(null)
      setPhase('idle')
    }
  }, [pending, activeQuestionId])

  const callOn = useCallback((seat) => {
    if (finished) {
      const person = report?.people.find(p => p.seat === seat)
      if (person) setOpenPerson(person)
      return
    }
    if (activeQuestionId) return
    const question = pending.find(q => q.seat === seat)
    if (!question) return

    debug('calling on', question.name, 'seat', seat, 'shot', question.screenshot)
    audioPlayback.current?.stop()
    window.speechSynthesis?.cancel()
    setSpeaking(false)
    setActiveQuestionId(question.id)
    setAnswer('')
    clearTranscript()
    setPhase('walking')
    setDwell(0)
    dwellRef.current = { id:null, time:0 }
    clearTimeout(approachTimer.current)
    approachTimer.current = setTimeout(() => setPhase('asking'), 3000)
  }, [activeQuestionId, clearTranscript, finished, pending, report])

  // ---- the agent speaks their question ------------------------------------

  useEffect(() => {
    if (phase !== 'asking' || !activeText) return
    const voiceProfile = getAudienceVoiceProfile(activeSeat)
    let cancelled = false

    const useBrowserVoice = () => {
      if (!('speechSynthesis' in window) || cancelled) return
      const utterance = new SpeechSynthesisUtterance(activeText)
      const installedVoices = window.speechSynthesis.getVoices()
      if (installedVoices.length) {
        utterance.voice = installedVoices[activeSeat % installedVoices.length]
      }
      utterance.rate = voiceProfile.rate
      utterance.pitch = Math.max(.72, Math.min(1.3, 1 + voiceProfile.detune / 900))
      utterance.onstart = () => !cancelled && setSpeaking(true)
      utterance.onend = () => !cancelled && setSpeaking(false)
      window.speechSynthesis.cancel()
      window.speechSynthesis.speak(utterance)
    }

    async function speak() {
      const ready = isMayaSpeechReady({ text: activeText, profile: voiceProfile })
      setAudioStatus(ready ? `Maya · ${activeName}` : `Buffering · ${activeName}`)
      try {
        const playback = await playMayaSpeech({ text: activeText, profile: voiceProfile })
        if (cancelled) {
          playback.stop()
          return
        }
        audioPlayback.current = playback
        setAudioStatus(`Maya · ${activeName}`)
        setSpeaking(true)
        await playback.ended
        if (!cancelled) setSpeaking(false)
      } catch (audioError) {
        if (cancelled) return
        console.warn('Maya TTS unavailable; using browser voice.', audioError)
        setAudioStatus('Browser voice fallback')
        useBrowserVoice()
      }
    }

    speak()
    return () => {
      cancelled = true
      audioPlayback.current?.stop()
      audioPlayback.current = null
      window.speechSynthesis?.cancel()
      setSpeaking(false)
    }
  }, [phase, activeText, activeName, activeSeat])

  useEffect(() => () => clearTimeout(approachTimer.current), [])

  // Whatever you say into the mic becomes the answer text you are about to send.
  useEffect(() => {
    if (transcript) setAnswer(transcript)
  }, [transcript])

  async function submitAnswer(text) {
    if (!activeQuestion || sending) return
    setSending(true)
    try {
      debug('answering', activeQuestion.id, JSON.stringify(text))
      await sendAnswer(runId, activeQuestion.id, text)
      if (listening) stopTranscription()
      clearTranscript()
      setAnswer('')
      setActiveQuestionId(null)
      setPhase('idle')
      audioPlayback.current?.stop()
      window.speechSynthesis?.cancel()
      setSpeaking(false)
      const state = await getRun(runId)
      setRun(state)
    } catch (e) {
      setError(e.message)
    } finally {
      setSending(false)
    }
  }

  // ---- gaze selection ------------------------------------------------------

  useEffect(() => {
    let raf
    const loop = now => {
      const dt = Math.min(.05, (now - lastFrame.current) / 1000)
      lastFrame.current = now

      if (activeQuestionId == null && gazeReady && !finished) {
        let bestId = null
        let bestDist = Infinity
        let secondBestDist = Infinity

        for (const [id, p] of screenPositions.current.entries()) {
          if (!raisedIds.has(id)) continue
          const d = Math.hypot(p.x - gaze.x, p.y - gaze.y)
          if (d < bestDist) {
            secondBestDist = bestDist
            bestDist = d
            bestId = id
          } else if (d < secondBestDist) {
            secondBestDist = d
          }
        }

        const targetRadius = Math.min(.075, Math.max(.032, secondBestDist * .46))
        if (bestId != null && bestDist < targetRadius) {
          if (dwellRef.current.id === bestId) dwellRef.current.time += dt
          else dwellRef.current = { id:bestId, time:0 }
          setHoveredId(bestId)
          setDwell(Math.min(1, dwellRef.current.time / 1.05))
          if (dwellRef.current.time >= 1.05) callOn(bestId)
        } else {
          dwellRef.current = { id:null, time:0 }
          setHoveredId(null)
          setDwell(0)
        }
      } else {
        setHoveredId(null)
        setDwell(0)
      }

      raf = requestAnimationFrame(loop)
    }

    raf = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(raf)
  }, [activeQuestionId, callOn, finished, gaze.x, gaze.y, gazeReady, raisedIds])

  function onPointerMove(e) {
    if (mode !== 'mouse') return
    setMouseGaze({ x: e.clientX / window.innerWidth, y: e.clientY / window.innerHeight })
  }

  function toggleTranscription() {
    if (listening) stopTranscription()
    else startTranscription()
  }

  // ---- presentation --------------------------------------------------------

  const hovered = hoveredId == null ? null : pending.find(q => q.seat === hoveredId)
  const gazeStyle = {
    left: `${gaze.x * 100}%`,
    top: `${gaze.y * 100}%`,
    '--dwell': `${Math.round(dwell * 360)}deg`,
  }

  const statusLine = !run
    ? 'Starting the swarm…'
    : run.status === 'error'
      ? `Failed: ${run.error}`
      : finished
        ? `Session over · score ${report?.score ?? '–'}/10 · click a person for their concerns`
        : activeQuestion
          ? phase === 'walking'
            ? 'Walking up with their laptop'
            : 'At the stage · sharing their screen'
          : pending.length
            ? `${pending.length} hand${pending.length > 1 ? 's' : ''} up · look at someone or click them`
            : `Round ${run.round}/${run.total_rounds} · ${run.action || 'testers exploring'}`

  const headline = activeQuestion
    ? `${activeQuestion.name} — ${activeQuestion.archetype}`
    : hovered
      ? `Raised hand · ${hovered.name} · ${Math.round(dwell * 100)}%`
      : 'Audience working'

  return (
    <main className="app" onPointerMove={onPointerMove}>
      <div className="sceneWrap">
        <AudienceScene
          gaze={gaze}
          activeId={activeId}
          hoveredId={hoveredId}
          raisedIds={raisedIds}
          phase={phase}
          speaking={speaking}
          onScreenPosition={onScreenPosition}
          screenshotUrl={activeQuestion ? shotUrl(activeQuestion.screenshot) : null}
          popups={popups}
          onPick={callOn}
        />
      </div>

      <div className="vignette" />

      <header className="topbar">
        <div className="brand"><span className="dot" /> CHORUS AUDIENCE</div>
        <div className="topStatus">
          <div className={`audioStatus ${speaking ? 'live':''}`}>
            <span className="dot" /> {audioStatus}
          </div>
          <div className={`tracking ${cameraEnabled ? 'live':''}`}>
            <span className="dot" />
            {mode === 'camera' ? cameraStatus : mode === 'mouse' ? 'mouse gaze' : 'tracking off'}
          </div>
        </div>
      </header>

      <div
        aria-hidden="true"
        className={`gazeCursor ${hoveredId != null ? 'lock':''}`}
        style={{ ...gazeStyle, opacity: gazeReady && !finished ? 1 : 0 }}
      >
        <span />
      </div>

      {runId && logFeed.length > 0 && (
        <aside className="agentLog" aria-live="polite">
          <div className="agentLogHead">Live agent log</div>
          {logFeed.map((entry, index) => (
            <div key={entry.id} className={`agentLogLine ${entry.kind}`} style={{ '--age': index }}>
              <span className="agentLogWho">{entry.name}</span>
              <span className="agentLogKind">{entry.kind}</span>
              <p>{entry.text}</p>
            </div>
          ))}
        </aside>
      )}

      {phase === 'asking' && activeQuestion && (
        <div className="questionWrap screenShareQuestion">
          <div className="question">“{activeQuestion.question}”</div>
        </div>
      )}

      {(listening || transcriptionError) && (
        <aside className={`transcriptPanel ${listening ? 'listening' : ''}`} aria-live="polite">
          <div className="transcriptHeader"><span><i /> Microphone</span></div>
          <p>{transcriptionError || transcript || 'Listening… start speaking.'}</p>
        </aside>
      )}

      {mode === 'camera' && (
        <aside className="cameraPanel">
          <video ref={videoRef} muted playsInline />
          <div className="cameraMeta">
            <span>camera · local</span>
            <span>{cameraStatus}</span>
          </div>
        </aside>
      )}

      {mode === 'camera' && calibration.active && (
        <div className="calibration" role="dialog" aria-modal="true" aria-label="Eye tracking calibration">
          <div className="calibrationHint">
            <strong>Keep your head comfortable</strong>
            <span>Look at the purple dot until it moves · {calibration.index + 1}/{calibration.total}</span>
          </div>
          <div
            className="calibrationTarget"
            style={{
              left: `${calibration.point.x * 100}%`,
              top: `${calibration.point.y * 100}%`,
              '--calibration-progress': `${calibration.progress * 360}deg`,
            }}
          >
            <span />
          </div>
        </div>
      )}

      {runId && (
        <div className="bottom">
          <section className="hud">
            <span className="statusDot" />
            <div className="who">
              <div className="name">{headline}</div>
              <div className="sub">{statusLine}</div>
            </div>
          </section>

          <form
            className="answerBar"
            onSubmit={event => { event.preventDefault(); submitAnswer(answer) }}
          >
            <input
              value={answer}
              onChange={event => setAnswer(event.target.value)}
              placeholder={
                activeQuestion
                  ? `Answer ${activeQuestion.name}…`
                  : 'Call on a raised hand to answer them'
              }
              disabled={!activeQuestion || sending}
            />
            <button
              type="button"
              className={listening ? 'micLive' : ''}
              onClick={toggleTranscription}
              disabled={!transcriptionSupported || !activeQuestion}
              aria-pressed={listening}
            >
              {listening ? 'Stop mic' : 'Mic'}
            </button>
            <button type="submit" className="primary" disabled={!activeQuestion || sending}>
              {sending ? 'Sending…' : 'I answered'}
            </button>
            <button
              type="button"
              onClick={() => submitAnswer('')}
              disabled={!activeQuestion || sending}
            >
              Skip
            </button>
          </form>
        </div>
      )}

      {finished && report && (
        <div className="reportBanner">
          <strong>Session report</strong>
          <span>{report.takeaway}</span>
        </div>
      )}

      {openPerson && (
        <div className="modalScrim" onClick={() => setOpenPerson(null)}>
          <div
            className="personModal"
            role="dialog"
            aria-modal="true"
            onClick={event => event.stopPropagation()}
          >
            <header>
              <div>
                <h2>{openPerson.name}</h2>
                <p>{openPerson.archetype} · {openPerson.stance} · scored {openPerson.score}/10</p>
              </div>
              <button onClick={() => setOpenPerson(null)}>Close</button>
            </header>
            {openPerson.concerns.length === 0 && <p className="empty">No blocking problems raised.</p>}
            <ol>
              {openPerson.concerns.map((concern, index) => (
                <li key={index}>
                  <div className="concernMeta">
                    step {concern.round} · {concern.page}
                    {concern.element ? ` · ${concern.element}` : ''}
                  </div>
                  <p>{concern.text}</p>
                  {concern.screenshot && (
                    <a href={shotUrl(concern.screenshot)} target="_blank" rel="noreferrer">
                      <img src={shotUrl(concern.screenshot)} alt="" />
                    </a>
                  )}
                </li>
              ))}
            </ol>
          </div>
        </div>
      )}

      {!runId && (
        <div className="intro">
          <div className="introCard">
            <div className="eyebrow">CHORUS · LIVE AUDIENCE TEST</div>
            <h1>Your testers sit in<br/>this room.</h1>
            <p>
              Every seat is a CHORUS agent exploring your site in its own browser. When
              one of them needs something from you, their hand goes up. Call on them,
              read the screen they are stuck on, and answer — then the next hand rises.
            </p>

            <label className="field">
              <span>Target URL</span>
              <input
                value={form.url}
                onChange={event => setForm({ ...form, url: event.target.value })}
              />
            </label>
            <div className="fieldRow">
              <label className="field">
                <span>Testers</span>
                <input
                  type="number" min="1" max="30"
                  value={form.population}
                  onChange={event => setForm({ ...form, population: event.target.value })}
                />
              </label>
              <label className="field">
                <span>Rounds</span>
                <input
                  type="number" min="1" max="12"
                  value={form.rounds}
                  onChange={event => setForm({ ...form, rounds: event.target.value })}
                />
              </label>
              <label className="checkField">
                <input
                  type="checkbox"
                  checked={form.fixture}
                  onChange={event => setForm({ ...form, fixture: event.target.checked })}
                />
                <span>Offline fixture run</span>
              </label>
            </div>

            <div className="introActions">
              <button className="primary" onClick={() => launch('camera')}>Start with camera</button>
              <button onClick={() => launch('mouse')}>Start with mouse</button>
            </div>

            {error && <div className="error">{error}</div>}
            <div className="tiny">
              Needs the API: <code>uvicorn chorus.api:app --port 8000</code> from <code>backend/</code>.
            </div>
          </div>
        </div>
      )}
    </main>
  )
}
