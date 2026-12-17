import { useEffect, useRef, useState } from 'react'
import { useParams, useSearchParams } from 'react-router'
import { ChefHat, Minus, Play, Plus, Printer, Quote } from 'lucide-react'
import { Button, ButtonLink } from '../components/brutalist/Button'
import { Dialog } from '../components/brutalist/Dialog'
import { DishArt } from '../components/brutalist/DishArt'
import { LoadingBlock, Notice } from '../components/brutalist/Notice'
import { Tag } from '../components/brutalist/Tag'
import { EvidencePanel } from '../components/recipe/EvidencePanel'
import { IngredientList } from '../components/recipe/IngredientList'
import { useAsync } from '../hooks/useAsync'
import { languageLabel } from '../config'
import { formatDate, formatTimestamp } from '../lib/format'
import { api } from '../services/api'
import type { Ingredient, Recipe } from '../types/recipe'

interface Moment {
  title: string
  startMs: number
  quote?: string
}

/** Plays the source recording from a timestamp, or explains why it can't yet. */
function MomentPlayer({ recipe, moment }: { recipe: Recipe; moment: Moment }) {
  const ref = useRef<HTMLVideoElement>(null)
  useEffect(() => {
    if (ref.current) ref.current.currentTime = moment.startMs / 1000
  }, [moment.startMs])

  return (
    <div className="flex flex-col gap-3">
      {recipe.sourceVideoUrl ? (
        <video ref={ref} src={recipe.sourceVideoUrl} controls playsInline className="aspect-video w-full border-2 border-ink bg-ink" />
      ) : (
        <div className="relative">
          <DishArt title={recipe.title} className="aspect-video w-full border-2 border-ink" />
          <span className="absolute bottom-2 left-2">
            <Tag tone="bright">Sample recipe · no video attached</Tag>
          </span>
        </div>
      )}
      {moment.quote && <q className="italic">{moment.quote}</q>}
    </div>
  )
}

function ServingsControl({ base, value, onChange }: { base: number; value: number; onChange: (n: number) => void }) {
  return (
    <div className="flex items-center gap-2">
      <button
        type="button"
        onClick={() => onChange(Math.max(1, value - 1))}
        aria-label="Fewer servings"
        className="flex size-10 items-center justify-center border-2 border-ink bg-surface-bright"
      >
        <Minus aria-hidden size={14} />
      </button>
      <span className="min-w-6 text-center font-display text-title font-bold tabular-nums" aria-live="polite">
        {value}
      </span>
      <button
        type="button"
        onClick={() => onChange(Math.min(base * 4, value + 1))}
        aria-label="More servings"
        className="flex size-10 items-center justify-center border-2 border-ink bg-surface-bright"
      >
        <Plus aria-hidden size={14} />
      </button>
    </div>
  )
}

function RecipeView({ recipe }: { recipe: Recipe }) {
  // Cook mode hands the chosen servings back in the address, so leaving it keeps the same amounts.
  const [params] = useSearchParams()
  const [servings, setServings] = useState(() => {
    const asked = Number(params.get('servings'))
    return recipe.servings && asked > 0 && asked <= recipe.servings * 4 ? asked : (recipe.servings ?? 1)
  })
  const cookHref = `/recipes/${recipe.recipeId}/cook${recipe.servings && servings !== recipe.servings ? `?servings=${servings}` : ''}`
  const [openIng, setOpenIng] = useState<Ingredient | null>(null)
  const [moment, setMoment] = useState<Moment | null>(null)
  const scale = recipe.servings ? servings / recipe.servings : 1
  const toCheck = recipe.ingredients.filter((i) => i.quantityStatus === 'conflicted').length
  // Conflicts have their own notice below; any other reason the pipeline gave is listed as written.
  const otherReasons = (recipe.reviewReasons ?? []).filter((r) => !r.includes('disagree'))

  return (
    <article className="flex flex-col gap-10 md:gap-14">
      {/* Header */}
      <header className="grid items-center gap-6 md:grid-cols-12 md:gap-10">
        <div className="flex flex-col gap-4 md:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Tag tone="highlight" shadow>
              Preserved family recipe
            </Tag>
            {recipe.cookName && <span className="font-mono text-label-sm uppercase text-ink-muted">By {recipe.cookName}</span>}
          </div>
          <h1 className="text-display-m md:text-display">{recipe.title}</h1>

          <dl className="grid grid-cols-3 border-2 border-ink bg-surface-container shadow-brutal-sm">
            <div className="flex flex-col items-center gap-1 border-r-2 border-ink p-2 text-center">
              <dt className="font-mono text-label-sm uppercase text-ink-muted">Language</dt>
              <dd className="font-display text-[15px] font-bold leading-5">{languageLabel(recipe.language)}</dd>
            </div>
            <div className="flex flex-col items-center gap-1 border-r-2 border-ink p-2 text-center">
              <dt className="font-mono text-label-sm uppercase text-ink-muted">Recorded</dt>
              <dd className="font-display text-[15px] font-bold leading-5">{formatDate(recipe.createdAt)}</dd>
            </div>
            <div className="flex flex-col items-center gap-1 p-2 text-center">
              <dt className="font-mono text-label-sm uppercase text-ink-muted">Servings</dt>
              <dd>
                {recipe.servings ? (
                  <ServingsControl base={recipe.servings} value={servings} onChange={setServings} />
                ) : (
                  <span className="font-display text-[15px] font-bold leading-5">Not said</span>
                )}
              </dd>
            </div>
          </dl>

          <div className="flex flex-col flex-wrap gap-3 sm:flex-row print:hidden">
            {recipe.steps.length > 0 && (
              <ButtonLink to={cookHref} variant="primary" size="lg" icon={<ChefHat aria-hidden size={20} />}>
                Start cooking
              </ButtonLink>
            )}
            {!(recipe.isSample && !recipe.sourceVideoUrl) && (
              <Button
                variant="secondary"
                size="lg"
                icon={<Play aria-hidden size={20} />}
                onClick={() => setMoment({ title: 'Full recording', startMs: 0 })}
              >
                Play original recording
              </Button>
            )}
            <Button variant="secondary" size="lg" icon={<Printer aria-hidden size={20} />} onClick={() => window.print()}>
              Print
            </Button>
          </div>
        </div>
        <div className="border-2 border-ink bg-surface-bright p-2 shadow-brutal-lg md:col-span-5">
          <DishArt title={recipe.title} className="h-56 border-2 border-ink md:h-72" />
        </div>
      </header>

      {recipe.isSample && (
        <Notice title="Sample recipe">
          Made to show how Andaaz Se works, from a scripted kitchen recording. The amounts and steps went through the same checks as a
          real recipe. There’s no video to play.
        </Notice>
      )}

      {otherReasons.length > 0 && (
        <Notice title="Please check this recipe with the cook">
          <ul className="list-disc pl-5">
            {otherReasons.map((r) => (
              <li key={r}>{r.charAt(0).toUpperCase() + r.slice(1)}.</li>
            ))}
          </ul>
        </Notice>
      )}

      {toCheck > 0 && (
        <Notice title={`${toCheck} ${toCheck === 1 ? 'thing' : 'things'} to check with the cook`}>
          What we heard and what we saw didn’t match. We kept both instead of guessing — tap the item marked “Needs your check”.
        </Notice>
      )}

      {/* Ingredients */}
      <section aria-labelledby="ing-heading" className="flex flex-col gap-4">
        <div className="flex items-end justify-between gap-2 border-b-2 border-ink pb-2">
          <h2 id="ing-heading" className="text-headline-m md:text-headline">
            Ingredients
          </h2>
          <span className="font-mono text-label-sm uppercase text-ink-muted">{recipe.ingredients.length} items</span>
        </div>
        <p className="border-2 border-ink bg-highlight p-3 text-[14px] font-medium leading-5">
          Amounts marked <strong>≈</strong> are estimates from what we heard and saw — not weighed. The cook’s own words are always
          kept. Tap any ingredient to see why.
        </p>
        <IngredientList ingredients={recipe.ingredients} scale={scale} onOpen={setOpenIng} />
      </section>

      {/* Steps + quotes */}
      <section className="grid items-start gap-8 md:grid-cols-12 md:gap-10">
        <div className="flex flex-col gap-4 md:col-span-8">
          <div className="flex items-end justify-between gap-2 border-b-2 border-ink pb-2">
            <h2 className="text-headline-m md:text-headline">Cooking steps</h2>
            <span className="font-mono text-label-sm uppercase text-ink-muted">{recipe.steps.length} steps</span>
          </div>
          <ol className="flex flex-col gap-4">
            {recipe.steps.map((step) => (
              <li key={step.order} className="flex flex-col gap-3 border-2 border-ink bg-surface-bright p-4 shadow-brutal md:p-5">
                <div className="flex items-center justify-between gap-2 border-b-2 border-ink pb-2">
                  <h3 className="text-title-lg">Step {String(step.order).padStart(2, '0')}</h3>
                  <span className="border border-ink bg-surface px-2 py-0.5 font-mono text-label tabular-nums">
                    {formatTimestamp(step.startMs)}
                  </span>
                </div>
                <p className="md:text-[17px] md:leading-7">{step.instruction}</p>
                <Button
                  size="sm"
                  variant="highlight"
                  className="self-start print:hidden"
                  icon={<Play aria-hidden size={14} />}
                  onClick={() => setMoment({ title: `Step ${String(step.order).padStart(2, '0')}`, startMs: step.startMs, quote: step.quote })}
                >
                  Watch this moment
                </Button>
              </li>
            ))}
          </ol>
        </div>

        {recipe.kitchenQuotes.length > 0 && (
          <aside className="flex flex-col gap-4 border-2 border-ink bg-surface-container p-4 shadow-brutal md:sticky md:top-24 md:col-span-4">
            <div className="flex items-center justify-between">
              <h2 className="text-title-lg">Straight from the kitchen</h2>
              <Quote aria-hidden size={22} />
            </div>
            {recipe.kitchenQuotes.map((q) => (
              <blockquote key={q.startMs} className="border-2 border-ink bg-surface-bright p-3 text-[14px] italic leading-5">
                “{q.text}”
                <span className="mt-1 block font-mono text-label-sm not-italic text-ink-muted">
                  — {recipe.cookName ?? 'The cook'} at {formatTimestamp(q.startMs)}
                </span>
              </blockquote>
            ))}
          </aside>
        )}
      </section>

      <Dialog
        open={openIng !== null}
        onClose={() => setOpenIng(null)}
        title={openIng?.displayName ?? ''}
        subtitle="How we worked this out"
      >
        {openIng && (
          <EvidencePanel
            ing={openIng}
            scale={scale}
            onSeek={(ms) => {
              setOpenIng(null)
              setMoment({ title: openIng.displayName, startMs: ms, quote: openIng.originalExpression ?? undefined })
            }}
          />
        )}
      </Dialog>

      <Dialog
        open={moment !== null}
        onClose={() => setMoment(null)}
        title={moment?.title ?? ''}
        subtitle={moment ? `From ${formatTimestamp(moment.startMs)}` : undefined}
      >
        {moment && <MomentPlayer recipe={recipe} moment={moment} />}
      </Dialog>
    </article>
  )
}

export function RecipePage() {
  const { recipeId = '' } = useParams()
  const [state, reload] = useAsync(() => api.getRecipe(recipeId), [recipeId])

  if (state.status === 'loading') return <LoadingBlock label="Opening the recipe" />
  if (state.status === 'error') {
    const notFound = (state.error as { status?: number }).status === 404
    return (
      <div className="flex max-w-xl flex-col gap-4">
        <h1 className="text-headline-m">{notFound ? 'This recipe isn’t in the cookbook.' : 'We couldn’t open this recipe.'}</h1>
        <Notice tone="error">{state.error.message}</Notice>
        <div className="flex gap-3">
          {!notFound && (
            <Button variant="primary" onClick={reload}>
              Try again
            </Button>
          )}
          <ButtonLink to="/library">Back to the cookbook</ButtonLink>
        </div>
      </div>
    )
  }
  return <RecipeView key={state.data.recipeId} recipe={state.data} />
}
