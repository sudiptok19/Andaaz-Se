import { Ear, Eye, Play } from 'lucide-react'
import type { Ingredient } from '../../types/recipe'
import { ConfidenceBadge, QuantityStatusTag } from '../brutalist/Tag'
import { CONFIDENCE_HELP } from '../../lib/confidence'
import { formatTimestamp, quantityText } from '../../lib/format'

const METHOD_LABEL: Record<string, string> = {
  stated_standard_measure: 'The cook named a standard measure',
  stated_count: 'The cook gave a count',
  stated_measure_plus_density: 'Stated measure converted with an ingredient density range',
  visual_volume_plus_density: 'Volume judged from the video × ingredient density range',
  visual_pour_duration: 'Judged from how long the pour lasted on video',
  household_utensil_hint: 'Household utensil of unknown size (a weak clue)',
  none: 'Not estimated — not enough evidence',
}

/** Explains one ingredient amount: what was said, what was seen, and what was assumed. */
export function EvidencePanel({
  ing,
  scale,
  onSeek,
}: {
  ing: Ingredient
  scale: number
  onSeek?: (ms: number) => void
}) {
  const q = quantityText(ing, scale)
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <QuantityStatusTag status={ing.quantityStatus} />
        <ConfidenceBadge confidence={ing.confidence} />
      </div>

      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 border-2 border-ink bg-surface-container p-3">
        <dt className="font-mono text-label uppercase">Said</dt>
        <dd className="italic">{ing.originalExpression ? `“${ing.originalExpression}”` : 'Not spoken — seen on video'}</dd>
        <dt className="font-mono text-label uppercase">Amount</dt>
        <dd className="font-mono font-medium">{q ?? 'Kept as spoken'}</dd>
        <dt className="font-mono text-label uppercase">How</dt>
        <dd>{METHOD_LABEL[ing.method] ?? ing.method}</dd>
      </dl>

      {ing.confidence && <p className="text-[14px] text-ink-muted">{CONFIDENCE_HELP[ing.confidence]}</p>}
      {ing.userFacingNote && <p className="border-l-4 border-primary pl-3 font-medium">{ing.userFacingNote}</p>}

      {ing.evidenceRefs.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="font-mono text-label uppercase">Evidence</h3>
          <ul className="flex flex-col gap-2">
            {ing.evidenceRefs.map((ev) => (
              <li key={ev.ref} className="flex items-start gap-3 border-2 border-ink bg-surface-bright p-2">
                <span className="flex size-8 shrink-0 items-center justify-center border-2 border-ink bg-highlight" title={ev.type === 'speech' ? 'Heard' : 'Seen'}>
                  {ev.type === 'speech' ? <Ear aria-hidden size={16} /> : <Eye aria-hidden size={16} />}
                  <span className="sr-only">{ev.type === 'speech' ? 'Heard' : 'Seen'}</span>
                </span>
                <span className="flex-1 text-[14px] leading-5">{ev.excerpt}</span>
                {onSeek ? (
                  <button
                    type="button"
                    onClick={() => onSeek(ev.startMs)}
                    className="inline-flex shrink-0 items-center gap-1 border-2 border-ink bg-surface px-1.5 py-0.5 font-mono text-label tabular-nums"
                    aria-label={`Watch from ${formatTimestamp(ev.startMs)}`}
                  >
                    <Play aria-hidden size={12} />
                    {formatTimestamp(ev.startMs)}
                  </button>
                ) : (
                  <span className="shrink-0 font-mono text-label tabular-nums">{formatTimestamp(ev.startMs)}</span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {ing.assumptions.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="font-mono text-label uppercase">Assumptions</h3>
          <ul className="list-disc space-y-1 pl-5 text-[14px] leading-5">
            {ing.assumptions.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
