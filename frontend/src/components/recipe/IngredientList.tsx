import { ChevronRight } from 'lucide-react'
import type { Ingredient } from '../../types/recipe'
import { ConfidenceBadge, QuantityStatusTag } from '../brutalist/Tag'
import { quantityText } from '../../lib/format'

function QuantityCell({ ing, scale }: { ing: Ingredient; scale: number }) {
  const q = quantityText(ing, scale)
  if (q) return <span className="font-mono text-[15px] font-medium tabular-nums">{q}</span>
  if (ing.quantityStatus === 'conflicted') return <span className="font-mono text-[14px]">Unclear — check</span>
  return <span className="font-mono text-[14px] text-ink-muted">As spoken</span>
}

function Original({ ing }: { ing: Ingredient }) {
  if (!ing.originalExpression) return <span className="text-[14px] text-ink-muted">Seen on video, not spoken</span>
  return <q className="text-[14px] italic text-ink-muted">{ing.originalExpression}</q>
}

/** Mobile: stacked cards. Desktop: a table. Each row opens the evidence panel. */
export function IngredientList({
  ingredients,
  scale,
  onOpen,
}: {
  ingredients: Ingredient[]
  scale: number
  onOpen: (ing: Ingredient) => void
}) {
  return (
    <>
      <ul className="flex flex-col gap-3 md:hidden">
        {ingredients.map((ing) => (
          <li key={ing.ingredientId}>
            <button
              type="button"
              onClick={() => onOpen(ing)}
              className="flex w-full flex-col gap-2 border-2 border-ink bg-surface-bright p-4 text-left shadow-brutal-sm"
              aria-label={`${ing.displayName}: see how this amount was worked out`}
            >
              <div className="flex items-start justify-between gap-2">
                <span className="font-display text-title font-bold">{ing.displayName}</span>
                <ChevronRight aria-hidden size={20} className="mt-0.5 shrink-0" />
              </div>
              <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                <QuantityCell ing={ing} scale={scale} />
                <Original ing={ing} />
              </div>
              <div className="flex flex-wrap gap-2">
                <QuantityStatusTag status={ing.quantityStatus} />
                {ing.confidence && <ConfidenceBadge confidence={ing.confidence} />}
              </div>
            </button>
          </li>
        ))}
      </ul>

      <div className="hidden overflow-x-auto border-2 border-ink bg-surface-bright shadow-brutal md:block">
        <table className="w-full border-collapse text-left">
          <thead className="border-b-2 border-ink bg-surface-container font-mono text-label uppercase">
            <tr>
              <th scope="col" className="p-3">Ingredient</th>
              <th scope="col" className="p-3">Amount</th>
              <th scope="col" className="p-3">The cook said</th>
              <th scope="col" className="p-3">Confidence</th>
              <th scope="col" className="p-3">
                <span className="sr-only">Details</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {ingredients.map((ing) => (
              <tr key={ing.ingredientId} className="border-b-2 border-ink last:border-b-0 hover:bg-surface">
                <th scope="row" className="p-3 font-display text-title font-bold">
                  {ing.displayName}
                </th>
                <td className="p-3">
                  <div className="flex flex-col items-start gap-1">
                    <QuantityCell ing={ing} scale={scale} />
                    <QuantityStatusTag status={ing.quantityStatus} />
                  </div>
                </td>
                <td className="p-3">
                  <Original ing={ing} />
                </td>
                <td className="p-3">
                  <ConfidenceBadge confidence={ing.confidence} />
                </td>
                <td className="p-3 text-right">
                  <button
                    type="button"
                    onClick={() => onOpen(ing)}
                    className="brutal-press border-2 border-ink bg-surface-bright px-2 py-1 font-mono text-label uppercase"
                  >
                    Why?<span className="sr-only"> — how the amount for {ing.displayName} was worked out</span>
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}
