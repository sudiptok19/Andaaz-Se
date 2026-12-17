import type { ReactNode } from 'react'
import type { Confidence, QuantityStatus } from '../../types/recipe'

type Tone = 'paper' | 'bright' | 'highlight' | 'primary' | 'sage' | 'ink'

const toneClass: Record<Tone, string> = {
  paper: 'bg-surface-container text-ink',
  bright: 'bg-surface-bright text-ink',
  highlight: 'bg-highlight text-ink',
  primary: 'bg-primary text-ink',
  sage: 'bg-sage text-ink',
  ink: 'bg-ink text-surface',
}

/** Small uppercase mono label: categories, stages, metadata. */
export function Tag({
  tone = 'bright',
  shadow = false,
  children,
  className = '',
}: {
  tone?: Tone
  shadow?: boolean
  children: ReactNode
  className?: string
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 border-2 border-ink px-2 py-0.5 font-mono text-label-sm uppercase whitespace-nowrap ${toneClass[tone]} ${shadow ? 'shadow-brutal-sm' : ''} ${className}`}
    >
      {children}
    </span>
  )
}

const confidenceTone: Record<Confidence, Tone> = { high: 'sage', medium: 'highlight', low: 'primary' }

/** Confidence is always spelled out in text; colour is only a secondary cue. */
export function ConfidenceBadge({ confidence }: { confidence: Confidence | null }) {
  if (!confidence) return <Tag tone="paper">No estimate</Tag>
  return <Tag tone={confidenceTone[confidence]}>{confidence} confidence</Tag>
}

export function QuantityStatusTag({ status }: { status: QuantityStatus }) {
  switch (status) {
    case 'stated':
      return <Tag tone="sage">Stated by cook</Tag>
    case 'estimated':
      return <Tag tone="highlight">Estimate</Tag>
    case 'not_estimated':
      return <Tag tone="paper">As spoken</Tag>
    case 'conflicted':
      return <Tag tone="primary">Needs your check</Tag>
  }
}
