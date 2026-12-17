import { useState } from 'react'
import { ChevronDown, Ear } from 'lucide-react'
import { useAsync } from '../../hooks/useAsync'
import { languageLabel } from '../../config'
import { formatTimestamp } from '../../lib/format'
import { api } from '../../services/api'
import { LoadingBlock, Notice } from '../brutalist/Notice'
import { Tag } from '../brutalist/Tag'

const PREVIEW_LINES = 6

/** "What we heard" — the cook's words, exactly as transcribed, with timestamps. */
export function TranscriptPanel({ jobId }: { jobId: string }) {
  const [state] = useAsync(() => api.getTranscript(jobId), [jobId])
  const [expanded, setExpanded] = useState(false)

  if (state.status === 'loading') return <LoadingBlock label="Fetching what we heard" />
  if (state.status === 'error') return <Notice tone="error">We couldn’t load the transcript just now.</Notice>

  const t = state.data
  const lines = expanded ? t.segments : t.segments.slice(0, PREVIEW_LINES)
  return (
    <section aria-labelledby="heard-heading" className="flex flex-col gap-3 border-2 border-ink bg-surface-container p-4 shadow-brutal">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="heard-heading" className="flex items-center gap-2 text-title-lg">
          <Ear aria-hidden size={22} /> What we heard
        </h2>
        <div className="flex flex-wrap gap-2">
          {t.languages.map((l) => (
            <Tag key={l} tone="highlight">
              {languageLabel(l)}
            </Tag>
          ))}
          <Tag>{t.segments.length} lines</Tag>
        </div>
      </div>
      <ol className="flex flex-col gap-2">
        {lines.map((s) => (
          <li key={s.eventId} className="flex items-start gap-3 border-2 border-ink bg-surface-bright p-2">
            <span className="shrink-0 border border-ink bg-surface px-1.5 py-0.5 font-mono text-label tabular-nums">
              {formatTimestamp(s.startMs)}
            </span>
            <span className="flex-1 text-[15px] leading-6">
              {s.text}
              {s.confidence != null && s.confidence < 0.6 && (
                <span className="ml-2 font-mono text-label-sm uppercase text-ink-muted">(unclear)</span>
              )}
            </span>
          </li>
        ))}
      </ol>
      {t.segments.length > PREVIEW_LINES && (
        <button
          type="button"
          onClick={() => setExpanded((e) => !e)}
          aria-expanded={expanded}
          className="inline-flex items-center gap-1 self-start font-mono text-label uppercase underline decoration-2 underline-offset-4"
        >
          <ChevronDown aria-hidden size={16} className={expanded ? 'rotate-180' : ''} />
          {expanded ? 'Show less' : `Show all ${t.segments.length} lines`}
        </button>
      )}
      <p className="text-[13px] text-ink-muted">Kept exactly as spoken — nothing is translated or tidied up.</p>
    </section>
  )
}
