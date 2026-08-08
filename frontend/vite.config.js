import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

function mayaTtsProxy(apiKey) {
  const handler = async (req, res, next) => {
    if (req.url !== '/api/maya/tts' || req.method !== 'POST') return next()

    if (!apiKey) {
      res.statusCode = 503
      res.setHeader('content-type', 'application/json')
      res.end(JSON.stringify({ error: 'MAYA_API_KEY is not configured.' }))
      return
    }

    try {
      let rawBody = ''
      for await (const chunk of req) {
        rawBody += chunk
        if (rawBody.length > 16_000) throw new Error('Request is too large.')
      }

      const body = JSON.parse(rawBody || '{}')
      if (typeof body.text !== 'string' || !body.text.trim()) {
        res.statusCode = 400
        res.setHeader('content-type', 'application/json')
        res.end(JSON.stringify({ error: 'Text is required.' }))
        return
      }

      const upstream = await fetch('https://tts.mayaresearch.ai/v1/tts', {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${apiKey}`,
          'content-type': 'application/json',
        },
        body: JSON.stringify({
          text: body.text.slice(0, 2_000),
          voice: body.voice === 'Arjun' ? 'Arjun' : 'Ananya',
          model: 'Maya 2 Native',
        }),
      })

      const responseBody = Buffer.from(await upstream.arrayBuffer())
      res.statusCode = upstream.status
      res.setHeader(
        'content-type',
        upstream.ok ? 'audio/L16; rate=24000; channels=1' : 'application/json'
      )
      res.setHeader('cache-control', 'no-store')
      res.end(responseBody)
    } catch (error) {
      res.statusCode = 500
      res.setHeader('content-type', 'application/json')
      res.end(JSON.stringify({ error: error.message || 'Maya request failed.' }))
    }
  }

  return {
    name: 'maya-tts-proxy',
    configureServer(server) {
      server.middlewares.use(handler)
    },
    configurePreviewServer(server) {
      server.middlewares.use(handler)
    },
  }
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')

  return {
    plugins: [react(), mayaTtsProxy(env.MAYA_API_KEY)],
  }
})
