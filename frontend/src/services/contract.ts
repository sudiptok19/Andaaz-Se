import type {
  CreateJobRequest,
  CreateJobResponse,
  Job,
  Recipe,
  RecipeSummary,
  Transcript,
  VisualObservations,
} from '../types/recipe'

/**
 * The frontend talks to the backend only through this interface (playbook §8).
 * Two implementations: mockApi (sample data, no backend) and httpApi (AWS).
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
  getTranscript(jobId: string): Promise<Transcript>
  getObservations(jobId: string): Promise<VisualObservations>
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
