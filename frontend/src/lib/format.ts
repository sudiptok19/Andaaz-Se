import type { Ingredient } from '../types/recipe'

/** 162000 → "02:42" (or "1:02:42" past an hour). */
export function formatTimestamp(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000))
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  const mm = String(m).padStart(2, '0')
  const ss = String(s).padStart(2, '0')
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' })
}

export function formatShortDate(iso: string): string {
  return new Date(iso).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' }).toUpperCase()
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

/**
 * Round a scaled quantity without inventing precision:
 * small amounts to 1 unit, larger ones to 5 or 10.
 */
function roundSensibly(n: number): number {
  if (n < 20) return Math.max(1, Math.round(n))
  if (n < 200) return Math.round(n / 5) * 5
  return Math.round(n / 10) * 10
}

/**
 * Text for an ingredient's quantity, scaled from the recorded servings.
 * Returns null when there is no number to show (the phrase is shown instead).
 */
export function quantityText(ing: Ingredient, scale = 1): string | null {
  if (ing.minQuantity == null || ing.maxQuantity == null || !ing.unit) return null
  if (ing.quantityStatus === 'not_estimated' || ing.quantityStatus === 'conflicted') return null
  const min = roundSensibly(ing.minQuantity * scale)
  const max = roundSensibly(ing.maxQuantity * scale)
  const prefix = ing.quantityStatus === 'estimated' ? '≈ ' : ''
  return min === max ? `${prefix}${min} ${ing.unit}` : `${prefix}${min}–${max} ${ing.unit}`
}
