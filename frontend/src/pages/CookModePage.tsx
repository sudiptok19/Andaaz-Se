import { useCallback, useEffect, useRef, useState, type MouseEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { ArrowLeft, ArrowRight, Check, Mic, MicOff, Pause, Play, RotateCcw, Volume2, VolumeX, X } from 'lucide-react'
import { Button, ButtonLink } from '../components/brutalist/Button'
import { LoadingBlock, Notice } from '../components/brutalist/Notice'
import { Tag } from '../components/brutalist/Tag'
import { useAsync } from '../hooks/useAsync'
import { useVoiceCommands } from '../hooks/useVoiceCommands'
import { useWakeLock } from '../hooks/useWakeLock'
import { formatTimestamp, quantityText } from '../lib/format'
import { api } from '../services/api'
import type { Ingredient, Recipe } from '../types/recipe'

/** Very short step moments still loop long enough to see what happens. */
const MIN_CLIP_MS = 4000
/** A signed video link that fails is fetched again at most this often. */
const REFRESH_EVERY_MS = 30_000

const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, n))
const pad = (n: number) => String(n).padStart(2, '0')

function amountText(ing: Ingredient, scale: number): string {
  const q = quantityText(ing, scale)
  if (q) return q
  if (ing.quantityStatus === 'conflicted') return 'check with the cook'
  return ing.originalExpression ? `“${ing.originalExpression}”` : 'amount not said'
}

function prefersReducedMotion() {
  return typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

/** Loops the stretch of the family's video that shows this step. Muted until asked, so it can start on its own. */
function StepClip({
  url,
  startMs,
  endMs,
  replay,
  onBroken,
}: {
  url: string
  startMs: number
  endMs: number
  replay: number
  onBroken: () => void
}) {
  const ref = useRef<HTMLVideoElement>(null)
  const wantPlay = useRef(!prefersReducedMotion())
  const [muted, setMuted] = useState(true)
  const [playing, setPlaying] = useState(false)
  const [duration, setDuration] = useState(Number.NaN)
  // A failed link is remembered by its address, so a fresh link clears the message by itself.
  const [brokenUrl, setBrokenUrl] = useState<string | null>(null)
  const broken = brokenUrl === url
  const start = startMs / 1000
  const end = Math.max(endMs, startMs + MIN_CLIP_MS) / 1000
  // A step timed past the end of the file (a model's rounding) loops the last few seconds instead.
  const startIn = (v: HTMLVideoElement) =>
    Number.isFinite(v.duration) && start >= v.duration - 0.5 ? Math.max(0, v.duration - MIN_CLIP_MS / 1000) : start

  // "Repeat" always plays, even if the clip was paused.
  const lastReplay = useRef(replay)
  useEffect(() => {
    if (replay !== lastReplay.current) wantPlay.current = true
    lastReplay.current = replay
    const v = ref.current
    if (!v) return
    const seek = () => {
      v.currentTime = startIn(v)
      if (wantPlay.current) v.play().catch(() => setPlaying(false))
    }
    if (v.readyState >= 1) seek()
    else v.addEventListener('loadedmetadata', seek, { once: true })
    return () => v.removeEventListener('loadedmetadata', seek)
    // startIn only reads `start`, which is listed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [start, replay, url])

  const loop = () => {
    const v = ref.current
    if (v && (v.currentTime >= end || v.currentTime < startIn(v) - 0.5)) v.currentTime = startIn(v)
  }
  // What actually loops, once the file's length is known.
  const known = Number.isFinite(duration)
  const shownStart = known && start >= duration - 0.5 ? Math.max(0, duration - MIN_CLIP_MS / 1000) : start
  const shownEnd = known ? Math.min(end, duration) : end

  const togglePlay = () => {
    const v = ref.current
    if (!v) return
    wantPlay.current = v.paused
    if (v.paused) void v.play().catch(() => setPlaying(false))
    else v.pause()
  }

  return (
    <div className="relative border-2 border-ink bg-ink shadow-brutal">
      <video
        ref={ref}
        src={url}
        muted={muted}
        playsInline
        preload="auto"
        onTimeUpdate={loop}
        onEnded={() => {
          const v = ref.current
          if (v) {
            v.currentTime = startIn(v)
            void v.play().catch(() => setPlaying(false))
          }
        }}
        onLoadedMetadata={(e) => setDuration(e.currentTarget.duration)}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onError={() => {
          setBrokenUrl(url)
          onBroken()
        }}
        className="aspect-video w-full"
        aria-label={`The cook’s video from ${formatTimestamp(startMs)}, repeating`}
      />
      {broken ? (
        <p className="absolute inset-0 flex items-center justify-center p-4 text-center font-mono text-label uppercase text-surface">
          The video didn’t load. The steps still work.
        </p>
      ) : (
        <>
          <span className="absolute left-2 top-2">
            <Tag tone="bright">
              <RotateCcw aria-hidden size={11} /> {formatTimestamp(shownStart * 1000)}–{formatTimestamp(shownEnd * 1000)}
            </Tag>
          </span>
          <div className="absolute bottom-2 right-2 flex gap-2">
            <button
              type="button"
              onClick={() => setMuted((m) => !m)}
              aria-label={muted ? 'Turn the cook’s voice on' : 'Mute the video'}
              className="flex size-11 items-center justify-center border-2 border-ink bg-surface-bright shadow-brutal-sm"
            >
              {muted ? <VolumeX aria-hidden size={20} /> : <Volume2 aria-hidden size={20} />}
            </button>
            <button
              type="button"
              onClick={togglePlay}
              aria-label={playing ? 'Pause the video' : 'Play the video'}
              className="flex size-11 items-center justify-center border-2 border-ink bg-surface-bright shadow-brutal-sm"
            >
              {playing ? <Pause aria-hidden size={20} /> : <Play aria-hidden size={20} />}
            </button>
          </div>
        </>
      )}
    </div>
  )
}

function ReadyScreen({ recipe, scale, servings }: { recipe: Recipe; scale: number; servings: number | null }) {
  const [have, setHave] = useState<ReadonlySet<string>>(new Set())
  const toggle = (id: string) =>
    setHave((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })

  return (
    <div className="mx-auto flex w-full max-w-2xl flex-col gap-5">
      <div className="flex flex-col gap-2">
        <Tag tone="highlight" shadow className="self-start">
          Get ready
        </Tag>
        <h1 className="text-display-m md:text-display">{recipe.title}</h1>
        {recipe.cookName && <p className="font-mono text-label uppercase text-ink-muted">As {recipe.cookName} makes it</p>}
      </div>

      <section aria-labelledby="gather" className="flex flex-col gap-3">
        <div className="flex items-end justify-between gap-2 border-b-2 border-ink pb-2">
          <h2 id="gather" className="text-title-lg">
            Gather these first
          </h2>
          <span className="font-mono text-label-sm uppercase text-ink-muted">
            {have.size}/{recipe.ingredients.length}
            {servings ? ` · for ${servings}` : ''}
          </span>
        </div>
        <ul className="flex flex-col gap-2">
          {recipe.ingredients.map((ing) => {
            const done = have.has(ing.ingredientId)
            return (
              <li key={ing.ingredientId}>
                <label
                  className={`flex min-h-13 cursor-pointer items-center gap-3 border-2 border-ink p-3 ${done ? 'bg-sage' : 'bg-surface-bright'}`}
                >
                  <input type="checkbox" className="sr-only" checked={done} onChange={() => toggle(ing.ingredientId)} />
                  <span aria-hidden className="flex size-7 shrink-0 items-center justify-center border-2 border-ink bg-surface-bright">
                    {done && <Check size={18} strokeWidth={3} />}
                  </span>
                  <span className="flex min-w-0 flex-1 flex-wrap items-baseline justify-between gap-x-3">
                    <span className={`font-display text-title font-bold ${done ? 'line-through' : ''}`}>{ing.displayName}</span>
                    <span className="font-mono text-[15px] tabular-nums">{amountText(ing, scale)}</span>
                  </span>
                </label>
              </li>
            )
          })}
        </ul>
        <p className="text-[14px] leading-5 text-ink-muted">
          Amounts marked <strong>≈</strong> are estimates, not weighed. Taste as you go, the way {recipe.cookName ?? 'the cook'} would.
        </p>
      </section>
    </div>
  )
}

function StepScreen({
  recipe,
  index,
  scale,
  replay,
  onVideoBroken,
}: {
  recipe: Recipe
  index: number
  scale: number
  replay: number
  onVideoBroken: () => void
}) {
  const step = recipe.steps[index - 1]
  const uses = (step.ingredientIds ?? [])
    .map((id) => recipe.ingredients.find((i) => i.ingredientId === id))
    .filter((i): i is Ingredient => i !== undefined)
  const url = recipe.sourceVideoUrl

  return (
    <div className={`mx-auto grid w-full items-start gap-5 md:gap-10 ${url ? 'max-w-6xl md:grid-cols-2' : 'max-w-3xl'}`}>
      {url && (
        <div data-no-tap className="md:sticky md:top-0">
          <StepClip url={url} startMs={step.startMs} endMs={step.endMs} replay={replay} onBroken={onVideoBroken} />
        </div>
      )}
      <div className="flex flex-col gap-4">
        <p className="font-mono text-label uppercase text-ink-muted">
          Step {pad(step.order)} of {pad(recipe.steps.length)} · at {formatTimestamp(step.startMs)} in the video
        </p>
        <p className="font-display text-[26px] font-bold leading-[32px] tracking-[-0.5px] md:text-[36px] md:leading-[42px]">
          {step.instruction}
        </p>
        {step.quote && (
          <blockquote className="border-l-4 border-ink pl-3 text-[17px] italic leading-6">
            “{step.quote}”
            <span className="mt-1 block font-mono text-label-sm not-italic text-ink-muted">— {recipe.cookName ?? 'The cook'}</span>
          </blockquote>
        )}
        {uses.length > 0 && (
          <div className="flex flex-col gap-2">
            <h2 className="font-mono text-label uppercase">You’ll need</h2>
            <ul className="flex flex-wrap gap-2">
              {uses.map((ing) => (
                <li key={ing.ingredientId} className="border-2 border-ink bg-highlight px-3 py-1.5 text-[15px] font-medium">
                  {ing.displayName} · <span className="font-mono tabular-nums">{amountText(ing, scale)}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  )
}

function DoneScreen({ recipe, onRestart }: { recipe: Recipe; onRestart: () => void }) {
  const quote = recipe.kitchenQuotes[0]
  return (
    <div className="mx-auto flex w-full max-w-2xl flex-col gap-5">
      <Tag tone="sage" shadow className="self-start">
        All steps done
      </Tag>
      <h1 className="text-display-m md:text-display">That’s every step {recipe.cookName ?? 'the cook'} showed.</h1>
      {quote && (
        <blockquote className="border-2 border-ink bg-surface-bright p-4 text-[17px] italic leading-6 shadow-brutal">
          “{quote.text}”
          <span className="mt-1 block font-mono text-label-sm not-italic text-ink-muted">— {recipe.cookName ?? 'The cook'}</span>
        </blockquote>
      )}
      <Button size="lg" className="self-start" icon={<RotateCcw aria-hidden size={20} />} onClick={onRestart}>
        Start again
      </Button>
    </div>
  )
}

function CookMode({ initial }: { initial: Recipe }) {
  const [recipe, setRecipe] = useState(initial)
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const askedServings = Number(params.get('servings'))
  const servings = recipe.servings && askedServings > 0 && askedServings <= recipe.servings * 4 ? askedServings : recipe.servings
  const scale = recipe.servings && servings ? servings / recipe.servings : 1
  const recipeHref = `/recipes/${recipe.recipeId}${servings !== recipe.servings ? `?servings=${servings}` : ''}`

  // 0 = get ready, 1..n = the steps, n + 1 = done. Kept for the tab, so a reload doesn't lose the place.
  const last = recipe.steps.length + 1
  const storeKey = `andaaz.cook.${recipe.recipeId}`
  const [index, setIndex] = useState(() => clamp(Number(sessionStorage.getItem(storeKey)) || 0, 0, last))
  const [replay, setReplay] = useState(0)
  useEffect(() => {
    sessionStorage.setItem(storeKey, String(index))
  }, [storeKey, index])

  const go = useCallback((delta: number) => setIndex((i) => clamp(i + delta, 0, last)), [last])
  const voice = useVoiceCommands((command) => {
    if (command === 'next') go(1)
    else if (command === 'back') go(-1)
    else setReplay((n) => n + 1)
  })
  const wake = useWakeLock()

  const main = useRef<HTMLElement>(null)
  // Braces matter: newer browsers return a promise from scrollTo, and an effect may only return a cleanup function.
  useEffect(() => {
    main.current?.scrollTo({ top: 0 })
  }, [index])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.altKey || e.ctrlKey || e.metaKey) return
      const onControl = e.target instanceof Element && e.target.closest('button, a, input, select, textarea') !== null
      if (e.key === 'ArrowRight' || e.key === 'PageDown' || (e.key === ' ' && !onControl)) go(1)
      else if (e.key === 'ArrowLeft' || e.key === 'PageUp') go(-1)
      else if (e.key.toLowerCase() === 'r' && !onControl) setReplay((n) => n + 1)
      else if (e.key === 'Escape') navigate(recipeHref)
      else return
      e.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [go, navigate, recipeHref])

  // Signed video links last 15 minutes; cooking takes longer. Ask for a fresh one when the old one stops working.
  const lastRefresh = useRef(0)
  const refreshVideo = useCallback(() => {
    if (Date.now() - lastRefresh.current < REFRESH_EVERY_MS) return
    lastRefresh.current = Date.now()
    api.getRecipe(recipe.recipeId).then(
      (fresh) => fresh.sourceVideoUrl && setRecipe((r) => ({ ...r, sourceVideoUrl: fresh.sourceVideoUrl })),
      () => undefined,
    )
  }, [recipe.recipeId])

  // Tap the left third to go back, anywhere else to go on. Buttons, links and the video keep their own taps.
  const onTap = (e: MouseEvent<HTMLElement>) => {
    if (index === last) return
    if ((e.target as HTMLElement).closest('button, a, input, label, video, [data-no-tap]')) return
    if (window.getSelection()?.toString()) return
    const box = e.currentTarget.getBoundingClientRect()
    go(e.clientX < box.left + box.width / 3 ? -1 : 1)
  }

  const step = index >= 1 && index < last ? recipe.steps[index - 1] : null
  const announce = index === 0 ? 'Get ready' : step ? `Step ${step.order} of ${recipe.steps.length}. ${step.instruction}` : 'All steps done'

  return (
    <div className="flex h-dvh flex-col bg-surface">
      <header className="flex items-center gap-2 border-b-2 border-ink bg-surface-container px-3 py-2">
        <Link
          to={recipeHref}
          aria-label="Leave cook mode"
          className="flex size-11 shrink-0 items-center justify-center border-2 border-ink bg-surface-bright shadow-brutal-sm"
        >
          <X aria-hidden size={22} />
        </Link>
        <div className="min-w-0 flex-1">
          <p className="font-mono text-label-sm uppercase text-ink-muted">Cook mode</p>
          <p className="truncate font-display text-title font-bold">{recipe.title}</p>
        </div>
        {wake === 'on' && (
          <Tag tone="sage" className="max-[359px]:hidden">
            Screen stays on
          </Tag>
        )}
        {voice.supported && (
          <button
            type="button"
            onClick={voice.toggle}
            aria-pressed={voice.listening}
            aria-label={voice.listening ? 'Stop voice commands' : 'Turn on voice commands'}
            className={`flex size-11 shrink-0 items-center justify-center border-2 border-ink shadow-brutal-sm ${voice.listening ? 'bg-primary' : 'bg-surface-bright'}`}
          >
            {voice.listening ? <Mic aria-hidden size={22} /> : <MicOff aria-hidden size={22} />}
          </button>
        )}
      </header>

      <div className="flex gap-1 border-b-2 border-ink bg-surface-container px-3 py-2" aria-hidden>
        {recipe.steps.map((s, i) => (
          <span key={s.order} className={`h-2 flex-1 border border-ink ${i < index ? 'bg-ink' : 'bg-surface-bright'}`} />
        ))}
      </div>

      {(voice.listening || voice.error) && (
        <div className="border-b-2 border-ink bg-ink px-3 py-2 text-surface" role="status">
          {voice.error ? (
            <p className="text-[14px] leading-5">{voice.error}</p>
          ) : (
            <>
              <p className="font-mono text-label uppercase">
                {voice.heard ? `Heard: “${voice.heard}”` : 'Listening · say “next”, “back” or “repeat”'}
              </p>
              <p className="text-[12px] leading-4 opacity-80">
                Also “aage”, “peeche”, “dobara”. Uses your browser’s speech service; Chrome sends the audio to Google.
              </p>
            </>
          )}
        </div>
      )}

      <p className="sr-only" aria-live="polite">
        {announce}
      </p>

      <main ref={main} onClick={onTap} className="flex-1 overflow-y-auto px-4 py-5 md:px-8 md:py-8">
        {index === 0 && <ReadyScreen recipe={recipe} scale={scale} servings={servings} />}
        {step && <StepScreen recipe={recipe} index={index} scale={scale} replay={replay} onVideoBroken={refreshVideo} />}
        {index === last && <DoneScreen recipe={recipe} onRestart={() => setIndex(0)} />}
        {index < last && (
          <p className="mx-auto mt-6 max-w-2xl text-center font-mono text-label-sm uppercase text-ink-muted">
            Tap the right side for next · left side to go back
          </p>
        )}
      </main>

      <nav
        aria-label="Steps"
        className="grid grid-cols-[auto_1fr] gap-3 border-t-2 border-ink bg-surface-container px-3 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]"
      >
        <button
          type="button"
          onClick={() => go(-1)}
          disabled={index === 0}
          aria-label="Previous step"
          className="brutal-press flex size-13 items-center justify-center border-2 border-ink bg-surface-bright disabled:opacity-40"
        >
          <ArrowLeft aria-hidden size={24} />
        </button>
        {index < last ? (
          <Button size="lg" variant="primary" icon={<ArrowRight aria-hidden size={20} />} onClick={() => go(1)}>
            {index === 0 ? 'Start cooking' : index === last - 1 ? 'Finish' : 'Next step'}
          </Button>
        ) : (
          <ButtonLink to={recipeHref} size="lg" variant="primary">
            Back to the recipe
          </ButtonLink>
        )}
      </nav>
    </div>
  )
}

export function CookModePage() {
  const { recipeId = '' } = useParams()
  const [state, reload] = useAsync(() => api.getRecipe(recipeId), [recipeId])

  if (state.status === 'success') return <CookMode key={state.data.recipeId} initial={state.data} />
  return (
    <div className="mx-auto flex min-h-dvh max-w-xl flex-col justify-center gap-4 p-6">
      {state.status === 'loading' ? (
        <LoadingBlock label="Getting the kitchen ready" />
      ) : (
        <>
          <h1 className="text-headline-m">We couldn’t open cook mode.</h1>
          <Notice tone="error">{state.error.message}</Notice>
          <div className="flex gap-3">
            <Button variant="primary" onClick={reload}>
              Try again
            </Button>
            <ButtonLink to="/library">Back to the cookbook</ButtonLink>
          </div>
        </>
      )}
    </div>
  )
}
