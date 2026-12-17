import type { JobStatus, Recipe, RecipeSummary, Transcript, VisualObservations } from '../types/recipe'
import { DEMO_RESULT_ID, SAMPLE_RECIPES } from '../mocks/recipes'
import { ApiError, type AndaazApi } from './contract'

// ---------------------------------------------------------------------------
// Mock implementation — state lives in localStorage so refreshes keep working.
// ---------------------------------------------------------------------------

const STORE_KEY = 'andaaz.mock.v2' // v2: demo data matches the real estimator (Phase 7)

interface MockJob {
  jobId: string
  title: string | null
  cookName: string | null
  language: string
  createdAt: string
  /** When upload completed and "processing" began (ms epoch); null until then. */
  queuedAt: number | null
}

interface MockStore {
  jobs: Record<string, MockJob>
  /** Recipes created by mock jobs. */
  recipes: Record<string, Recipe>
  deleted: string[]
}

function load(): MockStore {
  try {
    const raw = localStorage.getItem(STORE_KEY)
    if (raw) return JSON.parse(raw) as MockStore
  } catch {
    /* corrupted store — start fresh */
  }
  return { jobs: {}, recipes: {}, deleted: [] }
}

function save(store: MockStore) {
  localStorage.setItem(STORE_KEY, JSON.stringify(store))
}

const delay = (ms: number) => new Promise((r) => setTimeout(r, ms))

function randomId(prefix: string) {
  return `${prefix}_${crypto.randomUUID().replace(/-/g, '').slice(0, 12)}`
}

/** Stage timings for the simulated pipeline (ms after queuing). */
const MOCK_TIMELINE: { until: number; status: JobStatus; stage: string }[] = [
  { until: 1500, status: 'QUEUED', stage: 'Waiting for a free kitchen helper' },
  { until: 6000, status: 'TRANSCRIBING', stage: "Listening to the cook's words" },
  { until: 10500, status: 'ANALYSING_VIDEO', stage: 'Watching ingredients and actions' },
  { until: 15000, status: 'GENERATING_RECIPE', stage: 'Matching words to moments and writing the recipe' },
]

function allRecipes(store: MockStore): Recipe[] {
  return [...Object.values(store.recipes), ...SAMPLE_RECIPES].filter((r) => !store.deleted.includes(r.recipeId))
}

function summarise(r: Recipe): RecipeSummary {
  return {
    recipeId: r.recipeId,
    title: r.title,
    cookName: r.cookName,
    language: r.language,
    createdAt: r.createdAt,
    ingredientCount: r.ingredients.length,
    stepCount: r.steps.length,
    reviewRequired: r.reviewRequired,
  }
}

export const mockApi: AndaazApi = {
  mode: 'mock',

  async createJob(req) {
    await delay(300)
    const store = load()
    const jobId = randomId('job')
    store.jobs[jobId] = {
      jobId,
      title: req.title?.trim() || null,
      cookName: req.cookName?.trim() || null,
      language: req.language,
      createdAt: new Date().toISOString(),
      queuedAt: null,
    }
    save(store)
    return {
      jobId,
      upload: { method: 'POST', url: `mock://uploads/${jobId}/source`, fields: {} },
      expiresAt: new Date(Date.now() + 15 * 60_000).toISOString(),
    }
  },

  async uploadVideo(_target, file, onProgress, signal) {
    // Simulated transfer: ~3 s regardless of size. Real progress arrives in Phase 2.
    const total = file.size
    const steps = 30
    for (let i = 1; i <= steps; i++) {
      if (signal.aborted) throw new DOMException('Upload cancelled', 'AbortError')
      await delay(100)
      onProgress(Math.round((total * i) / steps), total)
    }
  },

  async completeJob(jobId) {
    await delay(250)
    const store = load()
    const job = store.jobs[jobId]
    if (!job) throw new ApiError(404, 'We could not find that upload.')
    // Idempotent: a repeated call does not restart processing.
    if (job.queuedAt == null) {
      job.queuedAt = Date.now()
      save(store)
    }
    return this.getJob(jobId)
  },

  async getJob(jobId) {
    await delay(150)
    if (jobId === 'job_demo_failed') {
      return {
        jobId,
        status: 'FAILED',
        stage: 'Listening stopped',
        createdAt: new Date().toISOString(),
        recipeId: null,
        title: 'Sample failed job',
        failedStage: 'TRANSCRIBING',
        error:
          "We couldn't make out the speech in this recording. Try a clip where the cook is closer to the phone, or pick the spoken language instead of auto-detect.",
      }
    }
    const store = load()
    const job = store.jobs[jobId]
    if (!job) throw new ApiError(404, 'We could not find that recipe job.')

    const base = { jobId, createdAt: job.createdAt, title: job.title, error: null }
    if (job.queuedAt == null) {
      return { ...base, status: 'UPLOAD_PENDING', stage: 'Waiting for the video', recipeId: null }
    }
    const elapsed = Date.now() - job.queuedAt
    const current = MOCK_TIMELINE.find((t) => elapsed < t.until)
    if (current)
      return {
        ...base,
        status: current.status,
        stage: current.stage,
        recipeId: null,
        hasTranscript: current.status === 'ANALYSING_VIDEO' || current.status === 'GENERATING_RECIPE',
        hasObservations: current.status === 'GENERATING_RECIPE',
      }

    // Finished: materialise a recipe for this job once.
    const recipeId = `rcp_${jobId.slice(4)}`
    if (!store.recipes[recipeId]) {
      const template = SAMPLE_RECIPES.find((r) => r.recipeId === DEMO_RESULT_ID)!
      store.recipes[recipeId] = {
        ...structuredClone(template),
        recipeId,
        jobId,
        title: job.title ?? 'Untitled family recipe',
        cookName: job.cookName,
        language: job.language === 'auto' ? template.language : job.language,
        createdAt: new Date().toISOString(),
      }
      save(store)
    }
    return { ...base, status: 'COMPLETED', stage: 'Recipe ready', recipeId, hasTranscript: true, hasObservations: true }
  },

  async getTranscript(jobId) {
    await delay(200)
    const template = SAMPLE_RECIPES.find((r) => r.recipeId === DEMO_RESULT_ID)!
    const segments = template.ingredients
      .flatMap((i) => i.evidenceRefs.filter((e) => e.type === 'speech'))
      .sort((a, b) => a.startMs - b.startMs)
      .map((e, n) => ({
        eventId: `speech-${String(n + 1).padStart(3, '0')}`,
        startMs: e.startMs,
        endMs: e.startMs + 3000,
        text: e.excerpt,
        language: 'hi-IN',
        speaker: 'cook',
        source: 'transcribe' as const,
        confidence: 0.9,
      }))
    const transcript: Transcript = {
      jobId,
      languages: ['hi-IN'],
      fullText: segments.map((s) => s.text).join(' '),
      durationMs: 258000,
      segments,
    }
    return transcript
  },

  async getObservations(jobId) {
    await delay(200)
    const template = SAMPLE_RECIPES.find((r) => r.recipeId === DEMO_RESULT_ID)!
    const seen = template.ingredients.flatMap((i) =>
      i.evidenceRefs.filter((e) => e.type === 'video').map((e) => ({ ingredient: i.displayName, e })),
    )
    const observations = seen
      .sort((a, b) => a.e.startMs - b.e.startMs)
      .map(({ ingredient, e }, n) => ({
        observationId: `visual-${String(n + 1).padStart(3, '0')}`,
        timestampMs: e.startMs,
        endMs: e.startMs + 4000,
        ingredientCandidates: [ingredient],
        action: 'added_to_pot',
        actionDescription: e.excerpt,
        utensil: null,
        container: null,
        visibleQuantityCue: null,
        occlusion: 'partial' as const,
        limitations: ['no reliable mass measurement from video'],
        source: 'nova_video_analysis' as const,
      }))
    const result: VisualObservations = { jobId, model: 'mock', observations, overallNotes: '', droppedCount: 0 }
    return result
  },

  async getRecipe(recipeId) {
    await delay(200)
    const recipe = allRecipes(load()).find((r) => r.recipeId === recipeId)
    if (!recipe) throw new ApiError(404, 'This recipe is not in your cookbook.')
    return recipe
  },

  async listRecipes() {
    await delay(200)
    return allRecipes(load())
      .sort((a, b) => b.createdAt.localeCompare(a.createdAt))
      .map(summarise)
  },

  async deleteRecipe(recipeId) {
    await delay(200)
    const store = load()
    delete store.recipes[recipeId]
    if (!store.deleted.includes(recipeId)) store.deleted.push(recipeId)
    save(store)
  },
}
