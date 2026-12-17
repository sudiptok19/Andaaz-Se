import { useEffect, useState } from 'react'

export type WakeLockState = 'on' | 'off' | 'unsupported'

/**
 * Keeps the screen awake while the component is mounted (Screen Wake Lock API).
 * The browser drops the lock when the tab is hidden, so it is taken again on return.
 */
export function useWakeLock(): WakeLockState {
  const supported = typeof navigator !== 'undefined' && 'wakeLock' in navigator
  const [state, setState] = useState<WakeLockState>(supported ? 'off' : 'unsupported')

  useEffect(() => {
    if (!supported) return
    let lock: WakeLockSentinel | null = null
    let alive = true

    const acquire = async () => {
      if (document.visibilityState !== 'visible' || (lock && !lock.released)) return
      try {
        const next = await navigator.wakeLock.request('screen')
        if (!alive) {
          void next.release()
          return
        }
        lock = next
        setState('on')
        next.addEventListener('release', () => alive && setState('off'))
      } catch {
        // Refused (battery saver, not visible, policy): the screen may sleep as usual.
        if (alive) setState('off')
      }
    }
    const onVisible = () => void acquire()

    void acquire()
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      alive = false
      document.removeEventListener('visibilitychange', onVisible)
      void lock?.release()
    }
  }, [supported])

  return state
}
