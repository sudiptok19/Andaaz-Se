import { useEffect } from 'react'
import { useNavigate, useParams } from 'react-router'
import { ButtonLink } from '../components/brutalist/Button'
import { LoadingBlock, Notice } from '../components/brutalist/Notice'
import { Tag } from '../components/brutalist/Tag'
import { StageList } from '../components/processing/StageList'
import { ObservationsPanel } from '../components/processing/ObservationsPanel'
import { TranscriptPanel } from '../components/processing/TranscriptPanel'
import { useJobPolling } from '../hooks/useJobPolling'
import type { JobStatus } from '../types/recipe'

const ACTIVE: JobStatus[] = ['TRANSCRIBING', 'ANALYSING_VIDEO', 'GENERATING_RECIPE']

function Pot() {
  return (
    <svg width="44" height="44" viewBox="0 0 36 36" aria-hidden>
      <path
        d="M12 7C12 5 14 4 14 2M18 7C18 5 20 4 20 2M24 7C24 5 26 4 26 2"
        stroke="#171717"
        strokeWidth="2"
        fill="none"
        className="motion-safe:animate-pulse"
      />
      <rect x="6" y="12" width="24" height="16" fill="#FF6B35" stroke="#171717" strokeWidth="2.5" />
      <path d="M3 15H6M30 15H33" stroke="#171717" strokeWidth="2.5" />
    </svg>
  )
}

export function ProcessingPage() {
  const { jobId = '' } = useParams()
  const navigate = useNavigate()
  const { job, lastActive, error } = useJobPolling(jobId)

  useEffect(() => {
    if (job?.status !== 'COMPLETED' || !job.recipeId) return
    const t = setTimeout(() => navigate(`/recipes/${job.recipeId}`, { replace: true }), 1200)
    return () => clearTimeout(t)
  }, [job?.status, job?.recipeId, navigate])

  if (!job && error) {
    return (
      <div className="flex max-w-xl flex-col gap-4">
        <h1 className="text-headline-m">We can’t find that recipe job.</h1>
        <Notice tone="error">{error.message}</Notice>
        <ButtonLink to="/new" variant="primary">
          Start a new recipe
        </ButtonLink>
      </div>
    )
  }
  if (!job) return <LoadingBlock label="Checking on your recipe" />

  const failed = job.status === 'FAILED'
  const review = job.status === 'NEEDS_REVIEW'
  const done = job.status === 'COMPLETED'
  const readyForCheck = review && !!job.recipeId
  const waiting = job.status === 'UPLOAD_PENDING' || job.status === 'QUEUED'
  const stageNo = ACTIVE.indexOf(job.status) + 1

  return (
    <div className="flex flex-col gap-8 md:gap-12">
      <section className="flex flex-col gap-3">
        <div className="flex items-center justify-between gap-2">
          <Tag shadow>{job.title || 'Your family recipe'}</Tag>
          <Pot />
        </div>
        <h1 className="text-display-m md:text-display">
          {failed
            ? 'The pot boiled over.'
            : done
              ? 'Your recipe is ready!'
              : readyForCheck
                ? 'Your recipe is ready — with a few questions.'
                : review
                  ? 'We need a family check.'
                  : 'We’re figuring out the andaaz…'}
        </h1>
        <p className="text-ink-muted md:text-[18px]">
          {failed
            ? 'Something went wrong while making this recipe.'
            : done
              ? 'Opening it now…'
              : review
                ? 'Some things were unclear, so we kept the cook’s words and marked what needs a look.'
                : 'Good things take a little time. You can leave this page — the recipe will be in your cookbook when it’s done.'}
        </p>
      </section>

      {/* Real backend state, in words. No percentage bar: we don't have true progress. */}
      <div aria-live="polite" className="flex flex-wrap items-center justify-between gap-2 border-2 border-ink bg-surface-bright p-3 shadow-brutal-sm font-mono text-label uppercase">
        <span>
          {stageNo > 0 ? `Stage ${String(stageNo).padStart(2, '0')} of 03` : waiting ? 'In the queue' : done ? 'All stages done' : 'Stopped'}
        </span>
        <span className="normal-case tracking-normal">{job.stage}</span>
      </div>

      <StageList status={job.status} lastActive={job.failedStage ?? lastActive} />

      {job.speechOnly && !done && (
        <Notice title="Working from the words only">
          We couldn’t make sense of the video this time, so the recipe will be built from what the cook said. Amounts the cook
          didn’t say out loud will be left for you to fill in.
        </Notice>
      )}

      {job.hasTranscript && !done && <TranscriptPanel jobId={job.jobId} />}

      {job.hasObservations && !done && <ObservationsPanel jobId={job.jobId} />}

      {error && !failed && <Notice>We lost touch with the kitchen for a moment — still trying to reconnect…</Notice>}

      {failed && (
        <div className="flex flex-col gap-4">
          <Notice tone="error" title="What happened">
            {job.error ?? 'Processing stopped unexpectedly.'}
          </Notice>
          <div className="flex flex-col gap-3 sm:flex-row">
            <ButtonLink to="/new" variant="primary">
              Upload the video again
            </ButtonLink>
            <ButtonLink to="/library">Back to the cookbook</ButtonLink>
          </div>
        </div>
      )}

      {review && (
        <div className="flex flex-col gap-4">
          <Notice title="A few things need a family check">
            {job.error ?? 'We made a recipe, but some parts were unclear. Please look it over.'}
          </Notice>
          {job.recipeId && (
            <ButtonLink to={`/recipes/${job.recipeId}`} variant="primary">
              Review the recipe
            </ButtonLink>
          )}
        </div>
      )}

      {done && job.recipeId && (
        <ButtonLink to={`/recipes/${job.recipeId}`} variant="primary" size="lg" className="self-start">
          Open the recipe →
        </ButtonLink>
      )}
    </div>
  )
}
