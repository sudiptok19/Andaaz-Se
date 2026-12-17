/**
 * Placeholder artwork for a recipe until a real video frame is available.
 * Deterministic per title so the same recipe always gets the same sticker.
 */
const palettes = [
  { bg: '#F7D928', pot: '#FF6B35' },
  { bg: '#A8C686', pot: '#F7D928' },
  { bg: '#FF6B35', pot: '#FFF7E8' },
  { bg: '#FFF7E8', pot: '#FF6B35' },
]

function hash(s: string) {
  let h = 0
  for (const c of s) h = (h * 31 + c.charCodeAt(0)) | 0
  return Math.abs(h)
}

export function DishArt({ title, className = '' }: { title: string; className?: string }) {
  const p = palettes[hash(title) % palettes.length]
  const initial = title.trim().charAt(0).toUpperCase() || 'A'
  return (
    <div
      role="img"
      aria-label={`Illustration for ${title}`}
      className={`relative flex items-center justify-center overflow-hidden ${className}`}
      style={{ backgroundColor: p.bg }}
    >
      <svg viewBox="0 0 160 110" className="h-3/4 max-h-40 w-auto" aria-hidden>
        <path d="M58 22c0-6 6-8 6-14M78 22c0-6 6-8 6-14M98 22c0-6 6-8 6-14" stroke="#171717" strokeWidth="4" fill="none" strokeLinecap="square" />
        <rect x="34" y="34" width="92" height="58" fill={p.pot} stroke="#171717" strokeWidth="5" />
        <rect x="28" y="30" width="104" height="10" fill="#171717" />
        <path d="M14 46h20M126 46h20" stroke="#171717" strokeWidth="6" />
        <text x="80" y="80" textAnchor="middle" fontFamily="Space Grotesk, sans-serif" fontWeight="700" fontSize="34" fill="#171717">
          {initial}
        </text>
      </svg>
      <svg viewBox="0 0 28 28" className="absolute right-3 top-3 size-7" aria-hidden>
        <path d="M14 2L17 11L26 14L17 17L14 26L11 17L2 14L11 11L14 2Z" fill="#FFFFFF" stroke="#171717" strokeWidth="2" />
      </svg>
    </div>
  )
}
