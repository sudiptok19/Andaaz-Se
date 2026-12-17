import { useEffect, useId, useRef, type ReactNode } from 'react'
import { X } from 'lucide-react'

/** Native <dialog> with a brutalist frame. Escape and backdrop clicks close it. */
export function Dialog({
  open,
  onClose,
  title,
  subtitle,
  children,
}: {
  open: boolean
  onClose: () => void
  title: string
  subtitle?: string
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()

  useEffect(() => {
    const el = ref.current
    if (!el) return
    if (open && !el.open) el.showModal()
    if (!open && el.open) el.close()
  }, [open])

  return (
    <dialog
      ref={ref}
      onClose={onClose}
      onClick={(e) => {
        if (e.target === ref.current) onClose()
      }}
      aria-labelledby={titleId}
      className="m-auto w-[calc(100%-2rem)] max-w-lg border-2 border-ink bg-surface-bright p-0 text-ink shadow-brutal-lg"
    >
      <header className="flex items-start justify-between gap-3 border-b-2 border-ink bg-surface-container p-4">
        <div className="flex flex-col gap-0.5">
          <h2 id={titleId} className="text-title-lg">
            {title}
          </h2>
          {subtitle && <span className="font-mono text-label uppercase text-ink-muted">{subtitle}</span>}
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close"
          className="flex size-10 shrink-0 items-center justify-center border-2 border-ink bg-surface-bright"
        >
          <X aria-hidden size={20} />
        </button>
      </header>
      <div className="flex max-h-[70vh] flex-col gap-4 overflow-y-auto p-4">{children}</div>
    </dialog>
  )
}
