import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import { PlusCircle, Search, Trash2 } from 'lucide-react'
import { Button, ButtonLink } from '../components/brutalist/Button'
import { Dialog } from '../components/brutalist/Dialog'
import { LoadingBlock, Notice } from '../components/brutalist/Notice'
import { RecipeCard } from '../components/recipe/RecipeCard'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import type { RecipeSummary } from '../types/recipe'

export function LibraryPage() {
  const [state, reload] = useAsync(() => api.listRecipes(), [])
  const [query, setQuery] = useState('')
  const [pendingDelete, setPendingDelete] = useState<RecipeSummary | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  const filtered = useMemo(() => {
    if (state.status !== 'success') return []
    const q = query.trim().toLowerCase()
    if (!q) return state.data
    return state.data.filter((r) => `${r.title} ${r.cookName ?? ''}`.toLowerCase().includes(q))
  }, [state, query])

  async function confirmDelete() {
    if (!pendingDelete) return
    setDeleting(true)
    setDeleteError(null)
    try {
      await api.deleteRecipe(pendingDelete.recipeId)
      setPendingDelete(null)
      reload()
    } catch {
      setDeleteError('We couldn’t delete it just now. Please try again.')
    } finally {
      setDeleting(false)
    }
  }

  return (
    <div className="flex flex-col gap-6 md:gap-10">
      <section className="flex flex-col gap-4 border-b-2 border-ink pb-6">
        <h1 className="text-display-m md:text-display">Our family cookbook.</h1>
        <label className="relative flex max-w-xl items-center">
          <span className="sr-only">Search recipes</span>
          <Search aria-hidden size={20} className="pointer-events-none absolute left-3" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search a dish or a family member…"
            className="w-full rounded-xs border-2 border-ink bg-surface-bright py-3 pl-10 pr-4 text-[16px] shadow-brutal-sm placeholder:text-ink-muted"
          />
        </label>
      </section>

      {state.status === 'loading' && <LoadingBlock label="Opening the cookbook" />}
      {state.status === 'error' && (
        <div className="flex flex-col items-start gap-3">
          <Notice tone="error">We couldn’t open the cookbook right now.</Notice>
          <Button onClick={reload}>Try again</Button>
        </div>
      )}

      {state.status === 'success' && state.data.length === 0 && (
        <div className="flex flex-col items-start gap-4 border-2 border-dashed border-ink p-6 md:p-10">
          <h2 className="text-headline-m">No recipes yet.</h2>
          <p className="max-w-[55ch] text-ink-muted">
            The best place to start is the dish everyone asks for — the one nobody has ever seen written down.
          </p>
          <ButtonLink to="/new" variant="primary" size="lg">
            Record the first recipe
          </ButtonLink>
        </div>
      )}

      {state.status === 'success' && state.data.length > 0 && (
        <>
          {filtered.length === 0 && <Notice>No recipes match “{query}”.</Notice>}
          <section aria-label="Recipes" className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3 lg:gap-6">
            {filtered.map((r) => (
              <RecipeCard
                key={r.recipeId}
                recipe={r}
                action={
                  <Button
                    size="sm"
                    variant="ghost"
                    icon={<Trash2 aria-hidden size={14} />}
                    onClick={() => setPendingDelete(r)}
                    aria-label={`Delete ${r.title}`}
                  >
                    Delete
                  </Button>
                }
              />
            ))}
            <Link
              to="/new"
              className="brutal-press flex min-h-48 flex-col items-center justify-center gap-2 border-2 border-ink bg-primary p-6 text-center"
            >
              <PlusCircle aria-hidden size={36} />
              <span className="font-display text-title-lg font-bold">Add a new recipe</span>
              <span className="text-[14px]">Record another family classic</span>
            </Link>
          </section>
        </>
      )}

      <Dialog open={pendingDelete !== null} onClose={() => !deleting && setPendingDelete(null)} title="Delete this recipe?">
        <p>
          <strong>{pendingDelete?.title}</strong> and its source video will be removed from the cookbook. This can’t be undone.
        </p>
        {deleteError && <Notice tone="error">{deleteError}</Notice>}
        <div className="flex flex-col gap-3 sm:flex-row-reverse">
          <Button variant="primary" onClick={confirmDelete} disabled={deleting}>
            {deleting ? 'Deleting…' : 'Yes, delete it'}
          </Button>
          <Button onClick={() => setPendingDelete(null)} disabled={deleting}>
            Keep it
          </Button>
        </div>
      </Dialog>
    </div>
  )
}
