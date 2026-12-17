import type {
  CreateJobRequest,
  CreateJobResponse,
  Job,
  JobStatus,
  Recipe,
  RecipeSummary,
} from '../types/recipe'
import { DEMO_RESULT_ID, SAMPLE_RECIPES } from '../mocks/recipes'

/**
 * The frontend talks to the backend only through this interface (playbook §8).
 * Phase 1 ships a mock; Phase 2 adds an HTTP implementation with the same shape.
 */
export interface AndaazApi {
  readonly mode: 'mock' | 'aws'
  createJob(req: CreateJobRequest): Promise<CreateJobResponse>
  uploadVideo(
    target: CreateJobResponse,
    file: File,
    onProgress: (loaded: number, total: number) => void,
    signal: AbortSignal,
  ): Promise<void>
  completeJob(jobId: string): Promise<Job>
  getJob(jobId: string): Promise<Job>
  getRecipe(recipeId: string): Promise<Recipe>
  listRecipes(): Promise<RecipeSummary[]>
  deleteRecipe(recipeId: string): Promise<void>
}

export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

// ---------------------------------------------------------------------------
// Mock implementation — state lives in localStorage so refreshes keep working.
// ---------------------------------------------------------------------------

const STORE_KEY = 'andaaz.mock.v1'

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
      uploadUrl: `mock://uploads/${jobId}/source`,
      requiredHeaders: { 'Content-Type': req.mimeType },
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
    if (current) return { ...base, status: current.status, stage: current.stage, recipeId: null }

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
    return { ...base, status: 'COMPLETED', stage: 'Recipe ready', recipeId }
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

export const api: AndaazApi = mockApi
