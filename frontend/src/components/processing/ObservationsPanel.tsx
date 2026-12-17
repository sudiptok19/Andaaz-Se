import { useState } from 'react'
import { ChevronDown, Eye } from 'lucide-react'
import { useAsync } from '../../hooks/useAsync'
import { formatTimestamp } from '../../lib/format'
import { api } from '../../services/api'
import type { VisualObservation } from '../../types/recipe'
import { LoadingBlock, Notice } from '../brutalist/Notice'
import { Tag } from '../brutalist/Tag'

const PREVIEW = 6

const ACTION_LABEL: Record<string, string> = {
  added_to_pot: 'Added',
  poured: 'Poured',
  stirred: 'Stirred',
  mixed: 'Mixed',
  chopped: 'Chopped',
  ground: 'Ground',
  kneaded: 'Kneaded',
  rolled: 'Rolled',
  fried: 'Fried',
  boiled: 'Boiled',
  covered: 'Covered',
  served: 'Served',
  measured: 'Measured',
  other: 'Seen',
}

function Moment({ o }: { o: VisualObservation }) {
  const [first, ...others] = o.ingredientCandidates
  return (
    <li className="flex items-start gap-3 border-2 border-ink bg-surface-bright p-2">
      <span className="shrink-0 border border-ink bg-surface px-1.5 py-0.5 font-mono text-label tabular-nums">
        {formatTimestamp(o.timestampMs)}
      </span>
      <div className="flex flex-1 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-2">
          <Tag tone="sage">{ACTION_LABEL[o.action] ?? 'Seen'}</Tag>
          {first && <span className="font-semibold">{first}</span>}
          {others.length > 0 && <span className="text-[13px] text-ink-muted">or {others.join(' / ')}</span>}
          {o.occlusion === 'heavy' && <span className="font-mono text-label-sm uppercase text-ink-muted">(hard to see)</span>}
        </div>
        <p className="text-[15px] leading-6">{o.actionDescription}</p>
        {o.visibleQuantityCue && <p className="text-[13px] text-ink-muted">Looks like: {o.visibleQuantityCue}</p>}
      </div>
    </li>
  )
}

/** "What we saw" — cooking moments the model could see in the video. Observations, not measurements. */
export function ObservationsPanel({ jobId }: { jobId: string }) {
  const [state] = useAsync(() => api.getObservations(jobId), [jobId])
  const [expanded, setExpanded] = useState(false)

  if (state.status === 'loading') return <LoadingBlock label="Fetching what we saw" />
  if (state.status === 'error') return <Notice tone="error">We couldn’t load the video notes just now.</Notice>

  const all = state.data.observations
  const shown = expanded ? all : all.slice(0, PREVIEW)
  return (
    <section aria-labelledby="saw-heading" className="flex flex-col gap-3 border-2 border-ink bg-surface-container p-4 shadow-brutal">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="saw-heading" className="flex items-center gap-2 text-title-lg">
          <Eye aria-hidden size={22} /> What we saw
        </h2>
        <Tag>{all.length} moments</Tag>
      </div>
      {all.length === 0 ? (
        <p className="text-[15px]">We couldn’t pick out any clear cooking moments in the video.</p>
      ) : (
        <ol className="flex flex-col gap-2">
          {shown.map((o) => (
            <Moment key={o.observationId} o={o} />
          ))}
        </ol>
      )}
      {all.length > PREVIEW && (
        <button
          type="button"
          onClick={() => setExpanded((e) => !e)}
          aria-expanded={expanded}
          className="inline-flex items-center gap-1 self-start font-mono text-label uppercase underline decoration-2 underline-offset-4"
        >
          <ChevronDown aria-hidden size={16} className={expanded ? 'rotate-180' : ''} />
          {expanded ? 'Show less' : `Show all ${all.length} moments`}
        </button>
      )}
      <p className="text-[13px] text-ink-muted">
        A camera can’t weigh food, so nothing here is a measurement. Times are approximate.
      </p>
    </section>
  )
}
