import { useCallback, useEffect, useState } from 'react'

export type AsyncState<T> =
  | { status: 'loading'; data?: undefined; error?: undefined }
  | { status: 'success'; data: T; error?: undefined }
  | { status: 'error'; data?: undefined; error: Error }

const same = (a: readonly unknown[], b: readonly unknown[]) => a.length === b.length && a.every((v, i) => Object.is(v, b[i]))

/**
 * Run an async loader on mount / when deps change. Results for stale deps are
 * ignored, and the state reads as "loading" until the current deps resolve.
 */
export function useAsync<T>(loader: () => Promise<T>, deps: readonly unknown[]) {
  const [nonce, setNonce] = useState(0)
  const [result, setResult] = useState<{ key: readonly unknown[]; state: AsyncState<T> } | null>(null)
  const key = [...deps, nonce]

  useEffect(() => {
    let alive = true
    loader().then(
      (data) => alive && setResult({ key, state: { status: 'success', data } }),
      (error: unknown) =>
        alive && setResult({ key, state: { status: 'error', error: error instanceof Error ? error : new Error(String(error)) } }),
    )
    return () => {
      alive = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, key)

  const reload = useCallback(() => setNonce((n) => n + 1), [])
  const state: AsyncState<T> = result && same(result.key, key) ? result.state : { status: 'loading' }
  return [state, reload] as const
}
