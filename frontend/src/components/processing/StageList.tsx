import { Check, Ear, Eye, NotebookPen } from 'lucide-react'
import type { JobStatus } from '../../types/recipe'

/**
 * The visible stages, each tied to a real backend status. A stage only shows
 * as done once the backend has moved past it — no animated fake progress.
 */
const STAGES: { status: JobStatus; label: string; title: string; detail: string; Icon: typeof Ear }[] = [
  { status: 'TRANSCRIBING', label: '01 — Listening', title: 'Understanding the cook’s words.', detail: 'Speech transcription', Icon: Ear },
  { status: 'ANALYSING_VIDEO', label: '02 — Watching', title: 'Recognising ingredients and cooking actions.', detail: 'Video understanding', Icon: Eye },
  {
    status: 'GENERATING_RECIPE',
    label: '03 — Writing',
    title: 'Matching words to moments, estimating amounts, writing the steps.',
    detail: 'Evidence + recipe',
    Icon: NotebookPen,
  },
]

const ORDER: JobStatus[] = ['UPLOAD_PENDING', 'QUEUED', 'TRANSCRIBING', 'ANALYSING_VIDEO', 'GENERATING_RECIPE', 'COMPLETED']

type StageState = 'done' | 'active' | 'next' | 'stopped'

function stageState(stage: JobStatus, current: JobStatus, lastActive: JobStatus | null): StageState {
  if (current === 'FAILED' || current === 'NEEDS_REVIEW') {
    if (stage === lastActive) return 'stopped'
    return lastActive && ORDER.indexOf(stage) < ORDER.indexOf(lastActive) ? 'done' : 'next'
  }
  const s = ORDER.indexOf(stage)
  const c = ORDER.indexOf(current)
  if (c > s) return 'done'
  if (c === s) return 'active'
  return 'next'
}

const style: Record<StageState, { card: string; chip: string; chipText: string; iconBox: string }> = {
  done: { card: 'bg-sage shadow-brutal', chip: 'bg-surface-bright', chipText: 'Done', iconBox: 'bg-surface-bright' },
  active: { card: 'bg-highlight shadow-brutal', chip: 'bg-primary', chipText: 'In progress', iconBox: 'bg-primary' },
  next: { card: 'bg-surface-container', chip: 'bg-transparent', chipText: 'Next', iconBox: 'bg-surface-bright' },
  stopped: { card: 'bg-surface-bright shadow-brutal border-l-8 border-l-error', chip: 'bg-surface-bright', chipText: 'Stopped here', iconBox: 'bg-surface-bright' },
}

export function StageList({ status, lastActive = null }: { status: JobStatus; lastActive?: JobStatus | null }) {
  return (
    <ol aria-label="Processing stages" className="grid gap-4 md:grid-cols-3 md:gap-6">
      {STAGES.map(({ status: s, label, title, detail, Icon }) => {
        const state = stageState(s, status, lastActive)
        const st = style[state]
        return (
          <li
            key={s}
            aria-current={state === 'active' ? 'step' : undefined}
            className={`flex items-start gap-4 border-2 border-ink p-4 md:flex-col md:p-5 ${st.card}`}
          >
            <div className={`flex size-10 shrink-0 items-center justify-center border-2 border-ink ${st.iconBox}`}>
              {state === 'done' ? <Check aria-hidden size={22} strokeWidth={3} /> : <Icon aria-hidden size={20} />}
            </div>
            <div className="flex flex-1 flex-col gap-1">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-label font-medium uppercase">{label}</span>
                <span className={`border border-ink px-1.5 py-0.5 font-mono text-label-sm uppercase ${st.chip}`}>{st.chipText}</span>
              </div>
              <p className="font-display text-title font-bold">{title}</p>
              <span className="font-mono text-label-sm">{detail}</span>
            </div>
          </li>
        )
      })}
    </ol>
  )
}
