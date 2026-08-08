import { useCallback, useEffect, useRef, useState } from 'react'

export default function useSpeechTranscription() {
  const recognitionRef = useRef(null)
  const finalTextRef = useRef('')
  const [transcript, setTranscript] = useState('')
  const [listening, setListening] = useState(false)
  const [error, setError] = useState('')
  const supported = typeof window !== 'undefined'
    && Boolean(window.SpeechRecognition || window.webkitSpeechRecognition)

  const stop = useCallback(() => {
    recognitionRef.current?.stop()
  }, [])

  const start = useCallback(() => {
    setError('')
    if (!supported) {
      setError('Live transcription requires Chrome or Edge.')
      return
    }

    recognitionRef.current?.abort()
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition
    const recognition = new Recognition()
    recognition.continuous = true
    recognition.interimResults = true
    recognition.lang = 'en-IN'
    finalTextRef.current = transcript ? `${transcript.trim()} ` : ''

    recognition.onstart = () => setListening(true)
    recognition.onresult = event => {
      let finalAddition = ''
      let interim = ''
      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const phrase = event.results[index][0].transcript
        if (event.results[index].isFinal) finalAddition += `${phrase.trim()} `
        else interim += phrase
      }
      if (finalAddition) finalTextRef.current += finalAddition
      setTranscript(`${finalTextRef.current}${interim}`.trim())
    }
    recognition.onerror = event => {
      if (event.error !== 'aborted' && event.error !== 'no-speech') {
        setError(`Transcription error: ${event.error}.`)
      }
    }
    recognition.onend = () => {
      setListening(false)
      recognitionRef.current = null
    }

    recognitionRef.current = recognition
    recognition.start()
  }, [supported, transcript])

  const clear = useCallback(() => {
    finalTextRef.current = ''
    setTranscript('')
    setError('')
  }, [])

  useEffect(() => () => recognitionRef.current?.abort(), [])

  return { supported, transcript, listening, error, start, stop, clear }
}
