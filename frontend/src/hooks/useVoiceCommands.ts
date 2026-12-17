import { useEffect, useRef, useState } from 'react'
import { parseCookCommand, type CookCommand } from '../lib/cookCommands'

/** The parts of the Web Speech API used here; not every TypeScript DOM library declares it. */
interface Recognition {
  lang: string
  continuous: boolean
  interimResults: boolean
  onresult: ((e: { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null
  onerror: ((e: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void
  abort(): void
}
type RecognitionCtor = new () => Recognition

function recognitionCtor(): RecognitionCtor | null {
  if (typeof window === 'undefined') return null
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null
}

const ERRORS: Record<string, string> = {
  'not-allowed': 'Microphone access was blocked. Allow it in the browser to use voice commands.',
  'service-not-allowed': 'This browser won’t run voice commands here.',
  'audio-capture': 'No microphone was found.',
  network: 'Voice commands need an internet connection.',
}

/**
 * Listens for short "next / back / repeat" commands while turned on. Off by default:
 * the browser's speech service may send audio to its maker (Google, in Chrome).
 */
export function useVoiceCommands(onCommand: (command: CookCommand) => void) {
  const supported = recognitionCtor() !== null
  const [listening, setListening] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [heard, setHeard] = useState<CookCommand | null>(null)
  const handler = useRef(onCommand)
  useEffect(() => {
    handler.current = onCommand
  })

  useEffect(() => {
    const Ctor = recognitionCtor()
    if (!listening || !Ctor) return
    const rec = new Ctor()
    rec.lang = 'en-IN'
    rec.continuous = true
    rec.interimResults = false
    let active = true
    let lastCommandAt = 0
    let restarts: number[] = []

    const stop = (message: string) => {
      active = false
      setError(message)
      setListening(false)
    }
    rec.onresult = (e) => {
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const result = e.results[i]
        if (!result.isFinal) continue
        const command = parseCookCommand(result[0].transcript)
        if (command && Date.now() - lastCommandAt > 700) {
          lastCommandAt = Date.now()
          setHeard(command)
          handler.current(command)
        }
      }
    }
    rec.onerror = (e) => {
      if (e.error === 'no-speech' || e.error === 'aborted') return
      stop(ERRORS[e.error] ?? 'Voice commands stopped. Tap the microphone to try again.')
    }
    // Browsers end a session after some silence; keep listening until turned off.
    rec.onend = () => {
      if (!active) return
      const now = Date.now()
      restarts = [...restarts.filter((t) => now - t < 10_000), now]
      if (restarts.length > 5) return stop('Voice commands kept stopping. Tap the microphone to try again.')
      try {
        rec.start()
      } catch {
        stop('Voice commands stopped. Tap the microphone to try again.')
      }
    }
    try {
      rec.start()
    } catch {
      stop('Voice commands couldn’t start in this browser.')
    }
    return () => {
      active = false
      rec.onend = null
      rec.abort()
    }
  }, [listening])

  useEffect(() => {
    if (!heard) return
    const t = setTimeout(() => setHeard(null), 1500)
    return () => clearTimeout(t)
  }, [heard])

  const toggle = () => {
    setError(null)
    setListening((on) => !on)
  }
  return { supported, listening, error, heard, toggle }
}
