/**
 * Shared contract between the frontend and the (future) AWS backend.
 * Mirrors the playbook's data model (§7) and API contract (§8).
 */

export type JobStatus =
  | 'UPLOAD_PENDING'
  | 'QUEUED'
  | 'TRANSCRIBING'
  | 'ANALYSING_VIDEO'
  | 'GENERATING_RECIPE'
  | 'COMPLETED'
  | 'NEEDS_REVIEW'
  | 'FAILED'

export const TERMINAL_STATUSES: readonly JobStatus[] = ['COMPLETED', 'NEEDS_REVIEW', 'FAILED']

export interface Job {
  jobId: string
  status: JobStatus
  /** Human-readable stage text written by the backend. */
  stage: string
  createdAt: string
  recipeId: string | null
  /** Safe, user-facing error message when status is FAILED / NEEDS_REVIEW. */
  error: string | null
  /** The stage that was running when the job failed or stopped. */
  failedStage?: JobStatus | null
  /** True once speech has been transcribed (GET /api/jobs/{jobId}/transcript). */
  hasTranscript?: boolean
  /** True once the video has been analysed (GET /api/jobs/{jobId}/observations). */
  hasObservations?: boolean
  /** True when video analysis failed and the recipe relies on speech alone. */
  speechOnly?: boolean
  title?: string | null
}

/** One timestamped stretch of speech, in the cook's own words (playbook §4.2). */
export interface SpeechEvent {
  eventId: string
  startMs: number
  endMs: number
  text: string
  language: string
  speaker: string
  source: 'transcribe'
  confidence: number | null
}

export interface Transcript {
  jobId: string
  languages: string[]
  fullText: string
  durationMs: number
  segments: SpeechEvent[]
}

/** One visible cooking moment, as Nova described it (playbook §4.3). Never contains measurements. */
export interface VisualObservation {
  observationId: string
  timestampMs: number
  endMs: number
  ingredientCandidates: string[]
  action: string
  actionDescription: string
  utensil: string | null
  container: string | null
  /** Quantity in words only ("two hand transfers"), never grams or ml. */
  visibleQuantityCue: string | null
  occlusion: 'none' | 'partial' | 'heavy'
  limitations: string[]
  source: 'nova_video_analysis'
}

export interface VisualObservations {
  jobId: string
  model: string
  observations: VisualObservation[]
  overallNotes: string
  droppedCount: number
}

export interface CreateJobRequest {
  fileName: string
  mimeType: string
  fileSize: number
  title?: string
  cookName?: string
  /** Transcribe language code, or "auto". */
  language: string
  context?: string
  /** Video length read by the browser; used to sanity-check model timestamps. */
  durationMs?: number
}

export interface CreateJobResponse {
  jobId: string
  /** Pre-signed S3 POST: S3 enforces the size limit and content type from the signed policy. */
  upload: { method: 'POST'; url: string; fields: Record<string, string> }
  expiresAt: string
}

export type Confidence = 'high' | 'medium' | 'low'

/**
 * stated        – the cook said a standard measure ("half a kilo").
 * estimated     – a range derived from evidence (video volume × density, etc.).
 * not_estimated – evidence too weak; only the original phrase is shown.
 * conflicted    – speech and video disagree; needs a human look.
 */
export type QuantityStatus = 'stated' | 'estimated' | 'not_estimated' | 'conflicted'

export interface EvidenceRef {
  type: 'speech' | 'video'
  ref: string
  startMs: number
  /** What was heard or seen, in the original language. */
  excerpt: string
}

export interface Ingredient {
  ingredientId: string
  canonicalName: string
  displayName: string
  /** Exactly what the cook said. null when the ingredient was only seen, never spoken. */
  originalExpression: string | null
  quantityStatus: QuantityStatus
  minQuantity: number | null
  maxQuantity: number | null
  unit: string | null
  confidence: Confidence | null
  method: string
  evidenceRefs: EvidenceRef[]
  assumptions: string[]
  userFacingNote?: string
}

export interface Step {
  order: number
  instruction: string
  startMs: number
  endMs: number
  evidenceRefs: string[]
  /** The cook's words around this step, if any. */
  quote?: string
  /** Ingredients used in this step. */
  ingredientIds?: string[]
}

export interface KitchenQuote {
  text: string
  startMs: number
}

export interface Recipe {
  recipeId: string
  jobId: string
  title: string
  cookName: string | null
  /** Transcribe language code, e.g. "hi-IN". */
  language: string
  createdAt: string
  servings: number | null
  durationMs: number | null
  ingredients: Ingredient[]
  steps: Step[]
  kitchenQuotes: KitchenQuote[]
  /** Short-lived signed URL, issued on read. Never stored. */
  sourceVideoUrl: string | null
  reviewRequired: boolean
  /** Why the family should check this recipe, in plain words (e.g. "the steps were drafted from the video timeline"). */
  reviewReasons?: string[]
  /** A sample recipe seeded for demos, not made from a family's video. */
  isSample?: boolean
}

export interface RecipeSummary {
  recipeId: string
  title: string
  cookName: string | null
  language: string
  createdAt: string
  ingredientCount: number
  stepCount: number
  reviewRequired: boolean
  isSample?: boolean
}
