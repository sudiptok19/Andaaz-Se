import type { AndaazApi } from './contract'
import { createHttpApi } from './httpApi'
import { mockApi } from './mockApi'

export { ApiError, type AndaazApi } from './contract'

/**
 * Set VITE_API_BASE_URL (the SAM stack's ApiUrl output) to use the real AWS backend.
 * Without it the app runs on sample data.
 */
const baseUrl = import.meta.env.VITE_API_BASE_URL?.trim()

export const api: AndaazApi = baseUrl ? createHttpApi(baseUrl) : mockApi
