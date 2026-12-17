import { useEffect, useState } from 'react'
import { api } from '../services/api'
import { TERMINAL_STATUSES, type Job, type JobStatus } from '../types/recipe'
import { JOB_POLL_INTERVAL_MS } from '../config'

const ACTIVE: readonly JobStatus[] = ['TRANSCRIBING', 'ANALYSING_VIDEO', 'GENERATING_RECIPE']

/**
 * Poll GET /api/jobs/{jobId} at a modest interval and stop at a terminal state.
 * Polling reads job state only — it never triggers model calls (playbook §9).
 * Also remembers the last in-progress stage, so a failure can show where it stopped.
 */
export function useJobPolling(jobId: string) {
  const [job, setJob] = useState<Job | null>(null)
  const [lastActive, setLastActive] = useState<JobStatus | null>(null)
  const [error, setError] = useState<Error | null>(null)

  useEffect(() => {
    let alive = true
    let timer: ReturnType<typeof setTimeout> | undefined
    let failures = 0

    const tick = async () => {
      try {
        const next = await api.getJob(jobId)
        if (!alive) return
        failures = 0
        setJob(next)
        if (ACTIVE.includes(next.status)) setLastActive(next.status)
        setError(null)
        if (TERMINAL_STATUSES.includes(next.status)) return
      } catch (e) {
        if (!alive) return
        failures += 1
        setError(e instanceof Error ? e : new Error(String(e)))
        // 404s are final; transient errors retry with backoff, up to 5 times.
        if ((e as { status?: number }).status === 404 || failures >= 5) return
      }
      timer = setTimeout(tick, JOB_POLL_INTERVAL_MS * Math.max(1, failures * 2))
    }

    tick()
    return () => {
      alive = false
      clearTimeout(timer)
    }
  }, [jobId])

  return { job, lastActive, error }
}
