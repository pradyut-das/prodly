const SAMPLE_RATE = 24_000
let sharedAudioContext = null

export function getAudienceVoiceProfile(personId) {
  // Co-prime multipliers distribute neighbouring seats across different
  // combinations instead of producing a left-to-right pitch staircase.
  return {
    id: personId,
    voice: personId % 2 === 0 ? 'Ananya' : 'Arjun',
    rate: .91 + ((personId * 17) % 19) * .01,
    detune: -165 + ((personId * 73) % 331),
    toneFrequency: 520 + ((personId * 137) % 1_480),
    toneGain: -3.5 + ((personId * 29) % 15) * .5,
    resonance: .7 + ((personId * 11) % 9) * .16,
  }
}

function getAudioContext() {
  const AudioContextClass = window.AudioContext || window.webkitAudioContext
  if (!AudioContextClass) throw new Error('Web Audio is unavailable in this browser.')
  if (!sharedAudioContext || sharedAudioContext.state === 'closed') {
    sharedAudioContext = new AudioContextClass({ sampleRate: SAMPLE_RATE })
  }
  return sharedAudioContext
}

export async function primeMayaAudio() {
  const context = getAudioContext()
  if (context.state === 'suspended') await context.resume()
}

// Decoded clips are cached as raw samples, keyed by what was said and who said
// it. A line is fetched the moment its hand goes up, so calling on someone
// plays instantly instead of waiting on the network.
const clipCache = new Map()

function clipKey(text, voice) {
  return `${voice}::${text}`
}

async function fetchClip(text, voice) {
  const response = await fetch('/api/maya/tts', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ text, voice }),
  })

  if (!response.ok) {
    let message = `Maya audio failed (${response.status}).`
    try {
      const payload = await response.json()
      if (payload.error) message = payload.error
    } catch {
      // Preserve the status-based message for non-JSON upstream errors.
    }
    throw new Error(message)
  }

  const pcm = await response.arrayBuffer()
  const sampleCount = Math.floor(pcm.byteLength / 2)
  if (!sampleCount) throw new Error('Maya returned an empty audio clip.')

  const samples = new Float32Array(sampleCount)
  const view = new DataView(pcm)
  for (let index = 0; index < sampleCount; index += 1) {
    samples[index] = view.getInt16(index * 2, true) / 32768
  }
  return samples
}

/** Warms the cache for a line. Safe to call repeatedly; only fetches once. */
export function prefetchMayaSpeech({ text, profile = getAudienceVoiceProfile(0) }) {
  if (!text) return Promise.reject(new Error('Nothing to say.'))
  const key = clipKey(text, profile.voice)
  if (!clipCache.has(key)) {
    clipCache.set(
      key,
      fetchClip(text, profile.voice).catch(error => {
        clipCache.delete(key) // a failed line must be retryable
        throw error
      })
    )
  }
  return clipCache.get(key)
}

/** True once the line can start with no network round trip. */
export function isMayaSpeechReady({ text, profile = getAudienceVoiceProfile(0) }) {
  return Boolean(text) && clipCache.has(clipKey(text, profile.voice))
}

export async function playMayaSpeech({ text, profile = getAudienceVoiceProfile(0) }) {
  const samples = await prefetchMayaSpeech({ text, profile })

  const context = getAudioContext()
  if (context.state === 'suspended') await context.resume()

  const audioBuffer = context.createBuffer(1, samples.length, SAMPLE_RATE)
  audioBuffer.getChannelData(0).set(samples)

  const source = context.createBufferSource()
  source.buffer = audioBuffer
  source.playbackRate.value = profile.rate
  source.detune.value = profile.detune

  const voiceTone = context.createBiquadFilter()
  voiceTone.type = 'peaking'
  voiceTone.frequency.value = profile.toneFrequency
  voiceTone.gain.value = profile.toneGain
  voiceTone.Q.value = profile.resonance

  const safetyGain = context.createGain()
  safetyGain.gain.value = .92
  source.connect(voiceTone)
  voiceTone.connect(safetyGain)
  safetyGain.connect(context.destination)

  let stopped = false
  const ended = new Promise(resolve => {
    source.onended = resolve
  })
  source.start()

  return {
    ended,
    stop() {
      if (stopped) return
      stopped = true
      try { source.stop() } catch { /* already stopped */ }
      source.disconnect()
      voiceTone.disconnect()
      safetyGain.disconnect()
    },
  }
}
