/** Upload limits keep demo cost, Transcribe time and Bedrock payloads bounded (playbook §9). */
export const MAX_UPLOAD_MB = 300
export const MAX_DURATION_MIN = 10
export const ACCEPTED_VIDEO_TYPES = ['video/mp4', 'video/quicktime', 'video/webm', 'video/x-m4v']
export const ACCEPTED_EXTENSIONS = ['.mp4', '.mov', '.webm', '.m4v']

export const JOB_POLL_INTERVAL_MS = 2500

/**
 * Speech languages offered to the cook. Codes are Amazon Transcribe language codes;
 * support must be re-verified against the chosen region in Phase 3.
 */
export const LANGUAGES: { code: string; label: string }[] = [
  { code: 'auto', label: 'Detect automatically' },
  { code: 'hi-IN', label: 'Hindi / Hinglish' },
  { code: 'bn-IN', label: 'Bengali' },
  { code: 'ta-IN', label: 'Tamil' },
  { code: 'te-IN', label: 'Telugu' },
  { code: 'mr-IN', label: 'Marathi' },
  { code: 'gu-IN', label: 'Gujarati' },
  { code: 'kn-IN', label: 'Kannada' },
  { code: 'ml-IN', label: 'Malayalam' },
  { code: 'pa-IN', label: 'Punjabi' },
  { code: 'en-IN', label: 'English (India)' },
]

export function languageLabel(code: string): string {
  return LANGUAGES.find((l) => l.code === code)?.label ?? code
}
