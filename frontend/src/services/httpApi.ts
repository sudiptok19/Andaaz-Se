import type { CreateJobResponse, Job, Recipe, RecipeSummary, Transcript, VisualObservations } from '../types/recipe'
import { ApiError, type AndaazApi } from './contract'

const OWNER_KEY = 'andaaz.ownerId'

/**
 * Demo identity: a random ID kept in this browser and sent as x-owner-id.
 * It keeps each browser's cookbook separate. It is not a login.
 */
function ownerId(): string {
  let id = localStorage.getItem(OWNER_KEY)
  if (!id) {
    id = crypto.randomUUID()
    localStorage.setItem(OWNER_KEY, id)
  }
  return id
}

interface ErrorBody {
  error?: { code?: string; message?: string; diagnosticId?: string }
}

export function createHttpApi(baseUrl: string): AndaazApi {
  const base = baseUrl.replace(/\/+$/, '')

  async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
    const headers: Record<string, string> = { 'x-owner-id': ownerId() }
    if (body !== undefined) headers['content-type'] = 'application/json'
    let res: Response
    try {
      res = await fetch(`${base}${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
    } catch {
      throw new ApiError(0, 'We couldn’t reach the kitchen. Check your internet connection and try again.')
    }
    const data = (await res.json().catch(() => null)) as (T & ErrorBody) | null
    if (!res.ok) {
      const err = data?.error
      const suffix = err?.diagnosticId ? ` (ref ${err.diagnosticId.slice(0, 8)})` : ''
      throw new ApiError(res.status, (err?.message ?? 'Something went wrong. Please try again.') + suffix)
    }
    return data as T
  }

  return {
    mode: 'aws',

    createJob: (req) => request<CreateJobResponse>('POST', '/api/jobs', req),

    uploadVideo(target, file, onProgress, signal) {
      // Direct browser → S3 upload with the pre-signed POST policy. XHR (not fetch) for upload progress.
      return new Promise<void>((resolve, reject) => {
        if (signal.aborted) return reject(new DOMException('Upload cancelled', 'AbortError'))
        const form = new FormData()
        for (const [k, v] of Object.entries(target.upload.fields)) form.append(k, v)
        form.append('file', file) // S3 requires the file to be the last field

        const xhr = new XMLHttpRequest()
        xhr.open('POST', target.upload.url)
        xhr.upload.onprogress = (e) => {
          // e.total includes multipart overhead; report in terms of the video's own size.
          if (e.lengthComputable) onProgress(Math.min(file.size, Math.round((e.loaded / e.total) * file.size)), file.size)
        }
        xhr.onload = () => {
          if (xhr.status >= 200 && xhr.status < 300) return resolve()
          const tooBig = xhr.responseText.includes('EntityTooLarge')
          reject(
            new ApiError(
              xhr.status,
              tooBig ? 'That video is too large to upload.' : 'Cloud storage rejected the upload. Please try again.',
            ),
          )
        }
        xhr.onerror = () => reject(new ApiError(0, 'The upload was interrupted. Check your connection and try again.'))
        xhr.onabort = () => reject(new DOMException('Upload cancelled', 'AbortError'))
        signal.addEventListener('abort', () => xhr.abort(), { once: true })
        xhr.send(form)
      })
    },

    completeJob: (jobId) => request<Job>('POST', `/api/jobs/${encodeURIComponent(jobId)}/complete`),
    getJob: (jobId) => request<Job>('GET', `/api/jobs/${encodeURIComponent(jobId)}`),
    getTranscript: (jobId) => request<Transcript>('GET', `/api/jobs/${encodeURIComponent(jobId)}/transcript`),
    getObservations: (jobId) => request<VisualObservations>('GET', `/api/jobs/${encodeURIComponent(jobId)}/observations`),
    getRecipe: (recipeId) => request<Recipe>('GET', `/api/recipes/${encodeURIComponent(recipeId)}`),
    listRecipes: async () => (await request<{ items: RecipeSummary[] }>('GET', '/api/recipes')).items,
    deleteRecipe: async (recipeId) => {
      await request('DELETE', `/api/recipes/${encodeURIComponent(recipeId)}`)
    },
  }
}
