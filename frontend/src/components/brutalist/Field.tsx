import { useId, type InputHTMLAttributes, type SelectHTMLAttributes, type TextareaHTMLAttributes } from 'react'

const controlClass =
  'w-full bg-surface-bright text-ink border-2 border-ink rounded-xs px-4 py-3 text-[16px] placeholder:text-ink-muted focus-visible:outline-3 focus-visible:outline-offset-2'

function Label({ htmlFor, label, hint }: { htmlFor: string; label: string; hint?: string }) {
  return (
    <label htmlFor={htmlFor} className="flex flex-wrap items-baseline justify-between gap-x-2 font-mono text-label uppercase">
      <span>{label}</span>
      {hint && <span className="normal-case tracking-normal text-ink-muted">{hint}</span>}
    </label>
  )
}

export function TextField({
  label,
  hint,
  ...rest
}: { label: string; hint?: string } & InputHTMLAttributes<HTMLInputElement>) {
  const id = useId()
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id} label={label} hint={hint} />
      <input id={id} className={controlClass} {...rest} />
    </div>
  )
}

export function TextAreaField({
  label,
  hint,
  ...rest
}: { label: string; hint?: string } & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const id = useId()
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id} label={label} hint={hint} />
      <textarea id={id} rows={3} className={`${controlClass} resize-y`} {...rest} />
    </div>
  )
}

export function SelectField({
  label,
  hint,
  options,
  ...rest
}: {
  label: string
  hint?: string
  options: { value: string; label: string }[]
} & SelectHTMLAttributes<HTMLSelectElement>) {
  const id = useId()
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id} label={label} hint={hint} />
      <select id={id} className={controlClass} {...rest}>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </div>
  )
}
