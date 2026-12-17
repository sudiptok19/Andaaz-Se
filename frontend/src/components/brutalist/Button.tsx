import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { Link, type LinkProps } from 'react-router'

type Variant = 'primary' | 'secondary' | 'highlight' | 'sage' | 'ghost'
type Size = 'sm' | 'md' | 'lg'

const variantClass: Record<Variant, string> = {
  primary: 'bg-primary text-ink',
  secondary: 'bg-surface-bright text-ink',
  highlight: 'bg-highlight text-ink',
  sage: 'bg-sage text-ink',
  ghost: 'bg-transparent text-ink shadow-none! hover:bg-surface-container',
}

const sizeClass: Record<Size, string> = {
  sm: 'min-h-9 px-3 py-1.5 font-mono text-label uppercase',
  md: 'min-h-11 px-4 py-2.5 font-mono text-[14px] tracking-[0.5px] uppercase',
  lg: 'min-h-13 px-6 py-3.5 font-display text-title uppercase tracking-wide',
}

function classes(variant: Variant, size: Size, block: boolean, extra?: string) {
  return [
    'brutal-press inline-flex items-center justify-center gap-2 border-2 border-ink rounded-xs font-medium text-center select-none',
    variantClass[variant],
    sizeClass[size],
    block ? 'w-full' : '',
    extra ?? '',
  ].join(' ')
}

interface CommonProps {
  variant?: Variant
  size?: Size
  block?: boolean
  icon?: ReactNode
  children: ReactNode
}

export function Button({
  variant = 'secondary',
  size = 'md',
  block = false,
  icon,
  children,
  className,
  type = 'button',
  ...rest
}: CommonProps & ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button type={type} className={classes(variant, size, block, className)} {...rest}>
      {icon}
      <span>{children}</span>
    </button>
  )
}

export function ButtonLink({
  variant = 'secondary',
  size = 'md',
  block = false,
  icon,
  children,
  className,
  ...rest
}: CommonProps & LinkProps) {
  return (
    <Link className={classes(variant, size, block, typeof className === 'string' ? className : '')} {...rest}>
      {icon}
      <span>{children}</span>
    </Link>
  )
}
