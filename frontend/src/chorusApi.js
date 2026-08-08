// Thin client for the CHORUS FastAPI bridge (backend/chorus/api.py).
// The swarm is the audience: its agents are the people in the room, and the
// questions it blocks on are the hands that go up.

// Every call is logged so a stalled run can be traced from the console.
const BASE = (import.meta.env.VITE_CHORUS_API || 'http://localhost:8000').replace(/\/$/, '')

const debug = (...args) => console.log('%c[chorus]', 'color:#a78bfa', ...args)

async function request(path, options) {
  debug('->', options?.method || 'GET', path)
  const response = await fetch(`${BASE}${path}`, {
    headers: { 'content-type': 'application/json' },
    ...options,
  })
  if (!response.ok) {
    const detail = await response.text().catch(() => '')
    console.error('[chorus] request failed', path, response.status, detail.slice(0, 300))
    throw new Error(`${response.status} ${detail.slice(0, 200) || response.statusText}`)
  }
  return response.json()
}

export { debug }

export function startRun({ url, population, rounds, fixture }) {
  return request('/api/runs', {
    method: 'POST',
    body: JSON.stringify({ url, population, rounds, fixture }),
  })
}

export function getRun(runId) {
  return request(`/api/runs/${runId}`)
}

export function sendAnswer(runId, questionId, answer) {
  return request(`/api/runs/${runId}/answer`, {
    method: 'POST',
    body: JSON.stringify({ question_id: questionId, answer }),
  })
}

export function shotUrl(path) {
  return path ? `${BASE}/api/shots/${path.split('/').map(encodeURIComponent).join('/')}` : null
}
