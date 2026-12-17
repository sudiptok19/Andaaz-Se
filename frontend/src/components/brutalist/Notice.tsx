import type { ReactNode } from 'react'
import { AlertTriangle, Info } from 'lucide-react'

/** Callout box. "error" uses an icon + text so it never relies on colour alone. */
export function Notice({
  tone = 'info',
  title,
  children,
}: {
  tone?: 'info' | 'tip' | 'error'
  title?: string
  children: ReactNode
}) {
  const bg = tone === 'tip' ? 'bg-highlight' : tone === 'error' ? 'bg-surface-bright' : 'bg-surface-container'
  const Icon = tone === 'error' ? AlertTriangle : Info
  return (
    <div
      role={tone === 'error' ? 'alert' : undefined}
      className={`flex items-start gap-3 border-2 border-ink p-3 shadow-brutal-sm ${bg} ${tone === 'error' ? 'border-l-8 border-l-error' : ''}`}
    >
      <Icon aria-hidden size={20} className={`mt-0.5 shrink-0 ${tone === 'error' ? 'text-error' : ''}`} />
      <div className="flex flex-col gap-1 text-[14px] leading-5 font-medium">
        {title && <strong className="font-display text-title">{title}</strong>}
        <div>{children}</div>
      </div>
    </div>
  )
}

export function LoadingBlock({ label = 'Loading' }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-3 border-2 border-dashed border-ink p-6 font-mono text-label uppercase">
      <span className="size-3 animate-pulse bg-primary motion-reduce:animate-none" aria-hidden />
      {label}…
    </div>
  )
}
