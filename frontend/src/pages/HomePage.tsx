import { ArrowRight, Video } from 'lucide-react'
import { Link } from 'react-router'
import { ButtonLink } from '../components/brutalist/Button'
import { DishArt } from '../components/brutalist/DishArt'
import { LoadingBlock, Notice } from '../components/brutalist/Notice'
import { Tag } from '../components/brutalist/Tag'
import { RecipeCard } from '../components/recipe/RecipeCard'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'

const HOW_IT_WORKS = [
  {
    n: '01',
    tone: 'bg-highlight',
    title: 'Record the cook, cooking.',
    body: 'They speak in their own language and cook their own way — no measuring cups needed.',
  },
  {
    n: '02',
    tone: 'bg-primary',
    title: 'We listen and watch.',
    body: 'Speech and video are matched moment by moment. “Ek mutthi” stays exactly as it was said.',
  },
  {
    n: '03',
    tone: 'bg-sage',
    title: 'Get a recipe anyone can follow.',
    body: 'Amounts come as honest ranges with a confidence label — or stay “as spoken” when we can’t tell.',
  },
]

function Star() {
  return (
    <svg width="28" height="28" viewBox="0 0 28 28" aria-hidden>
      <path d="M14 2L17 11L26 14L17 17L14 26L11 17L2 14L11 11L14 2Z" fill="#F7D928" stroke="#171717" strokeWidth="2" />
    </svg>
  )
}

export function HomePage() {
  const [recipes] = useAsync(() => api.listRecipes(), [])

  return (
    <div className="flex flex-col gap-12 md:gap-20">
      {/* Hero */}
      <section className="grid items-center gap-8 md:grid-cols-12 md:gap-10">
        <div className="flex flex-col gap-5 md:col-span-7">
          <div className="flex items-center justify-between gap-2">
            <Tag shadow>Family recipe archive</Tag>
            <Star />
          </div>
          <h1 className="text-display-m md:text-display">Some recipes are never written down.</h1>
          <p className="max-w-[52ch] text-ink-muted md:text-[18px] md:leading-7">
            They’re passed through hands, stories and a little bit of{' '}
            <em className="font-bold not-italic text-ink underline decoration-primary decoration-2 underline-offset-2">andaaz</em>. Record
            the cook at the stove, and we’ll turn it into a recipe the whole family can follow.
          </p>
          <div className="flex flex-col gap-3 pt-1 sm:flex-row">
            <ButtonLink to="/new" variant="primary" size="lg" icon={<Video aria-hidden size={20} />}>
              Record a recipe
            </ButtonLink>
            <ButtonLink to="/library" variant="secondary" size="lg">
              Explore recipes
            </ButtonLink>
          </div>
        </div>

        <div className="relative pt-4 md:col-span-5">
          <div className="absolute right-2 top-0 z-10 -rotate-2 border-2 border-ink bg-highlight px-4 py-1 shadow-brutal-sm">
            <span className="font-display text-[14px] font-bold">A recipe worth remembering.</span>
          </div>
          <div className="border-2 border-ink bg-surface-bright p-2 shadow-brutal-lg">
            <DishArt title="Dida's kitchen" className="h-56 border-2 border-ink md:h-72" />
            <div className="flex items-center justify-between pt-2 font-mono text-label-sm uppercase">
              <span className="text-ink-muted">Dida’s kitchen · Kolkata</span>
              <span>Rec · 04:18</span>
            </div>
          </div>
        </div>
      </section>

      {/* How it works */}
      <section aria-labelledby="how-heading" className="flex flex-col gap-5">
        <div className="flex items-center gap-2">
          <h2 id="how-heading" className="text-headline-m md:text-headline">
            How it works
          </h2>
          <ArrowRight aria-hidden strokeWidth={3} />
        </div>
        <ol className="grid gap-4 md:grid-cols-3 md:gap-6">
          {HOW_IT_WORKS.map((s) => (
            <li key={s.n} className="flex items-start gap-4 border-2 border-ink bg-surface-container p-4 shadow-brutal md:flex-col md:p-6">
              <span className={`shrink-0 border-2 border-ink px-2 py-1 font-mono text-[14px] font-medium ${s.tone}`}>{s.n}</span>
              <div className="flex flex-col gap-1">
                <h3 className="text-title md:text-title-lg">{s.title}</h3>
                <p className="text-[14px] leading-5 font-medium text-ink-muted">{s.body}</p>
              </div>
            </li>
          ))}
        </ol>
      </section>

      {/* Recently saved */}
      <section aria-labelledby="recent-heading" className="flex flex-col gap-5">
        <div className="flex items-end justify-between gap-2">
          <h2 id="recent-heading" className="text-headline-m md:text-headline">
            Recently saved
          </h2>
          <Link to="/library" className="inline-flex min-h-10 items-center font-mono text-label uppercase underline decoration-2 underline-offset-4">
            See all →
          </Link>
        </div>
        {recipes.status === 'loading' && <LoadingBlock label="Opening the cookbook" />}
        {recipes.status === 'error' && <Notice tone="error">We couldn’t open the cookbook right now. Please refresh to try again.</Notice>}
        {recipes.status === 'success' && recipes.data.length === 0 && (
          <div className="flex flex-col items-start gap-3 border-2 border-dashed border-ink p-6">
            <h3 className="text-title-lg">Your cookbook is waiting for its first recipe.</h3>
            <p className="text-ink-muted">Start with a dish someone in your family makes without ever measuring.</p>
            <ButtonLink to="/new" variant="primary">
              Record the first one
            </ButtonLink>
          </div>
        )}
        {recipes.status === 'success' && recipes.data.length > 0 && (
          <div className="grid gap-4 sm:grid-cols-2 md:grid-cols-3 md:gap-6">
            {recipes.data.slice(0, 3).map((r) => (
              <RecipeCard key={r.recipeId} recipe={r} />
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
