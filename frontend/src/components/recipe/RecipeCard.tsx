import type { ReactNode } from 'react'
import { Link } from 'react-router'
import type { RecipeSummary } from '../../types/recipe'
import { DishArt } from '../brutalist/DishArt'
import { Tag } from '../brutalist/Tag'
import { formatShortDate } from '../../lib/format'
import { languageLabel } from '../../config'

export function RecipeCard({ recipe, action }: { recipe: RecipeSummary; action?: ReactNode }) {
  return (
    <article className="flex flex-col overflow-hidden border-2 border-ink bg-surface-bright shadow-brutal">
      <Link to={`/recipes/${recipe.recipeId}`} className="group flex flex-1 flex-col focus-visible:outline-offset-[-3px]">
        <DishArt title={recipe.title} className="h-40 border-b-2 border-ink" />
        <div className="flex flex-1 flex-col gap-2 p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="flex flex-wrap gap-1">
              <Tag tone="highlight">{languageLabel(recipe.language)}</Tag>
              {recipe.isSample && <Tag>Sample</Tag>}
            </span>
            <span className="font-mono text-label-sm text-ink-muted">{formatShortDate(recipe.createdAt)}</span>
          </div>
          <h3 className="text-title-lg group-hover:underline group-hover:decoration-2 group-hover:underline-offset-4">{recipe.title}</h3>
          <p className="text-[14px] font-medium text-ink-muted">
            {recipe.cookName ? `By ${recipe.cookName} · ` : ''}
            {recipe.ingredientCount} ingredients · {recipe.stepCount} steps
          </p>
          {recipe.reviewRequired && (
            <span className="mt-auto self-start">
              <Tag tone="primary">Has items to check</Tag>
            </span>
          )}
        </div>
      </Link>
      {action && <div className="border-t-2 border-ink p-2">{action}</div>}
    </article>
  )
}
