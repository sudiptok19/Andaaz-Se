import { useEffect, useRef, useState, type ChangeEvent, type FormEvent, type SyntheticEvent } from 'react'
import { useNavigate } from 'react-router'
import { Camera, FileVideo, Lightbulb, RotateCcw, Upload, X } from 'lucide-react'
import { Button } from '../components/brutalist/Button'
import { SelectField, TextAreaField, TextField } from '../components/brutalist/Field'
import { Notice } from '../components/brutalist/Notice'
import { Tag } from '../components/brutalist/Tag'
import { ACCEPTED_EXTENSIONS, ACCEPTED_VIDEO_TYPES, LANGUAGES, MAX_DURATION_MIN, MAX_UPLOAD_MB } from '../config'
import { formatBytes, formatTimestamp } from '../lib/format'
import { api, ApiError } from '../services/api'

type Phase =
  | { kind: 'pick' }
  | { kind: 'ready' }
  | { kind: 'uploading'; loaded: number; total: number }
  | { kind: 'finishing' }
  | { kind: 'error'; message: string }

function validateFile(file: File): string | null {
  const ext = file.name.slice(file.name.lastIndexOf('.')).toLowerCase()
  const typeOk = ACCEPTED_VIDEO_TYPES.includes(file.type) || (file.type.startsWith('video/') && ACCEPTED_EXTENSIONS.includes(ext))
  if (!typeOk) return 'That file doesn’t look like a supported video. Please use MP4, MOV, WEBM or M4V.'
  if (file.size > MAX_UPLOAD_MB * 1024 * 1024)
    return `This video is ${formatBytes(file.size)}. Please keep it under ${MAX_UPLOAD_MB} MB — a shorter clip works best.`
  return null
}

export function NewRecipePage() {
  const navigate = useNavigate()
  const recordInput = useRef<HTMLInputElement>(null)
  const pickInput = useRef<HTMLInputElement>(null)
  const abortRef = useRef<AbortController | null>(null)

  const [file, setFile] = useState<File | null>(null)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [durationMs, setDurationMs] = useState<number | null>(null)
  const [fileError, setFileError] = useState<string | null>(null)
  const [phase, setPhase] = useState<Phase>({ kind: 'pick' })

  const [title, setTitle] = useState('')
  const [cookName, setCookName] = useState('')
  const [language, setLanguage] = useState('auto')
  const [context, setContext] = useState('')

  // Release the preview object URL when it changes or the page unmounts.
  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl)
    }
  }, [previewUrl])

  // Cancel an in-flight upload if the user navigates away.
  useEffect(() => () => abortRef.current?.abort(), [])

  const busy = phase.kind === 'uploading' || phase.kind === 'finishing'

  function onFileChosen(e: ChangeEvent<HTMLInputElement>) {
    const chosen = e.target.files?.[0]
    e.target.value = '' // allow choosing the same file again
    if (!chosen) return
    const problem = validateFile(chosen)
    if (problem) {
      setFileError(problem)
      return
    }
    setFileError(null)
    setFile(chosen)
    setDurationMs(null)
    setPreviewUrl(URL.createObjectURL(chosen))
    setPhase({ kind: 'ready' })
  }

  function onMetadata(e: SyntheticEvent<HTMLVideoElement>) {
    const seconds = e.currentTarget.duration
    if (!Number.isFinite(seconds)) return
    setDurationMs(seconds * 1000)
    if (seconds > MAX_DURATION_MIN * 60) {
      setFileError(
        `This clip is ${formatTimestamp(seconds * 1000)} long. Please trim it to ${MAX_DURATION_MIN} minutes or less — one dish per video works best.`,
      )
    }
  }

  function clearFile() {
    setFile(null)
    setPreviewUrl(null)
    setDurationMs(null)
    setFileError(null)
    setPhase({ kind: 'pick' })
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!file || fileError || busy) return
    const controller = new AbortController()
    abortRef.current = controller
    try {
      setPhase({ kind: 'uploading', loaded: 0, total: file.size })
      const target = await api.createJob({
        fileName: file.name,
        mimeType: file.type || 'video/mp4',
        fileSize: file.size,
        title,
        cookName,
        language,
        context,
        ...(durationMs != null ? { durationMs: Math.round(durationMs) } : {}),
      })
      await api.uploadVideo(target, file, (loaded, total) => setPhase({ kind: 'uploading', loaded, total }), controller.signal)
      setPhase({ kind: 'finishing' })
      await api.completeJob(target.jobId)
      navigate(`/processing/${target.jobId}`)
    } catch (err) {
      if ((err as Error).name === 'AbortError') {
        setPhase({ kind: 'ready' })
        return
      }
      setPhase({
        kind: 'error',
        message:
          err instanceof ApiError && err.status >= 400 && err.status < 500
            ? err.message
            : 'The upload didn’t go through. Check your connection and try again — your video is still here.',
      })
    } finally {
      abortRef.current = null
    }
  }

  const percent = phase.kind === 'uploading' && phase.total > 0 ? Math.round((phase.loaded / phase.total) * 100) : 0

  return (
    <div className="flex flex-col gap-6 md:gap-8">
      <div className="flex flex-col gap-2">
        <h1 className="text-headline-m md:text-headline">Let’s capture something delicious.</h1>
        <p className="max-w-[60ch] text-ink-muted">Point the phone at the pot. The cook can speak naturally, in any language they like.</p>
      </div>

      <form onSubmit={submit} className="grid items-start gap-6 md:grid-cols-12 md:gap-8">
        {/* Capture / preview */}
        <section aria-label="Video" className="flex flex-col gap-4 border-[3px] border-ink bg-surface-bright p-3 shadow-brutal-lg md:col-span-7 md:p-4">
          <input ref={recordInput} type="file" accept="video/*" capture="environment" className="sr-only" tabIndex={-1} onChange={onFileChosen} />
          <input
            ref={pickInput}
            type="file"
            accept={[...ACCEPTED_VIDEO_TYPES, ...ACCEPTED_EXTENSIONS].join(',')}
            className="sr-only"
            tabIndex={-1}
            onChange={onFileChosen}
          />

          {!file || !previewUrl ? (
            <div className="flex min-h-64 flex-col items-center justify-center gap-5 border-2 border-dashed border-ink bg-surface p-6 text-center md:min-h-96">
              <svg width="64" height="64" viewBox="0 0 36 36" aria-hidden>
                <path d="M12 7C12 5 14 4 14 2M18 7C18 5 20 4 20 2M24 7C24 5 26 4 26 2" stroke="#171717" strokeWidth="2" fill="none" />
                <rect x="6" y="12" width="24" height="16" fill="#FF6B35" stroke="#171717" strokeWidth="2.5" />
                <path d="M3 15H6M30 15H33" stroke="#171717" strokeWidth="2.5" />
              </svg>
              <div className="flex flex-col gap-1">
                <p className="font-display text-title-lg font-bold">Record now, or pick a video you already have.</p>
                <p className="text-[14px] text-ink-muted">
                  Up to {MAX_DURATION_MIN} minutes · {MAX_UPLOAD_MB} MB · MP4, MOV or WEBM
                </p>
              </div>
              <div className="flex w-full max-w-sm flex-col gap-3">
                <Button variant="primary" size="lg" block icon={<Camera aria-hidden size={20} />} onClick={() => recordInput.current?.click()}>
                  Record with camera
                </Button>
                <Button variant="secondary" size="lg" block icon={<Upload aria-hidden size={20} />} onClick={() => pickInput.current?.click()}>
                  Upload a video
                </Button>
              </div>
            </div>
          ) : (
            <>
              <div className="relative border-2 border-ink bg-ink">
                <video src={previewUrl} controls playsInline preload="metadata" onLoadedMetadata={onMetadata} className="aspect-video w-full bg-ink object-contain" />
                <div className="pointer-events-none absolute left-2 top-2">
                  <Tag tone="highlight">Clip ready{durationMs != null ? ` · ${formatTimestamp(durationMs)}` : ''}</Tag>
                </div>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex min-w-0 items-center gap-2 font-mono text-label uppercase">
                  <FileVideo aria-hidden size={16} className="shrink-0" />
                  <span className="truncate normal-case">{file.name}</span>
                  <span className="shrink-0 text-ink-muted">{formatBytes(file.size)}</span>
                </span>
                {!busy && (
                  <Button size="sm" variant="secondary" icon={<RotateCcw aria-hidden size={14} />} onClick={clearFile}>
                    Choose another
                  </Button>
                )}
              </div>
            </>
          )}

          {fileError && <Notice tone="error">{fileError}</Notice>}

        </section>

        {/* Details */}
        <aside className="flex flex-col gap-5 md:col-span-5">
          <Notice tone="tip">“No need to measure. Just cook the way you always do.”</Notice>

          <fieldset disabled={busy} className="flex flex-col gap-4 border-2 border-ink bg-surface-container p-4 shadow-brutal">
            <legend className="sr-only">Recipe details</legend>
            <TextField label="Recipe name" hint="Optional" placeholder="e.g. Dida’s chicken biryani" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={80} />
            <TextField label="Who is cooking?" hint="Optional" placeholder="e.g. Dida" value={cookName} onChange={(e) => setCookName(e.target.value)} maxLength={40} />
            <SelectField
              label="Spoken language"
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
              options={LANGUAGES.map((l) => ({ value: l.code, label: l.label }))}
            />
            <TextAreaField
              label="Anything we should know?"
              hint="Optional"
              placeholder="e.g. Serves four. The steel katori holds about one cup."
              value={context}
              onChange={(e) => setContext(e.target.value)}
              maxLength={300}
            />
          </fieldset>

          <div className="flex flex-col gap-3">
            {phase.kind === 'uploading' && (
              <div className="flex flex-col gap-2" aria-live="polite">
                <div className="flex items-center justify-between font-mono text-label uppercase">
                  <span>Uploading privately</span>
                  <span className="tabular-nums">
                    {percent}% · {formatBytes(phase.loaded)} of {formatBytes(phase.total)}
                  </span>
                </div>
                <div
                  className="h-5 w-full border-2 border-ink bg-surface"
                  role="progressbar"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={percent}
                  aria-label="Upload progress"
                >
                  <div className="h-full border-r-2 border-ink bg-primary" style={{ width: `${percent}%` }} />
                </div>
              </div>
            )}
            {phase.kind === 'finishing' && (
              <p role="status" className="font-mono text-label uppercase">
                Upload complete · starting the kitchen helpers…
              </p>
            )}
            {phase.kind === 'error' && <Notice tone="error">{phase.message}</Notice>}
            {phase.kind === 'uploading' ? (
              <Button variant="secondary" size="lg" block icon={<X aria-hidden size={20} />} onClick={() => abortRef.current?.abort()}>
                Cancel upload
              </Button>
            ) : (
              <Button type="submit" variant="primary" size="lg" block disabled={!file || !!fileError || busy}>
                {phase.kind === 'error' ? 'Try the upload again' : 'Make the recipe →'}
              </Button>
            )}
            <p className="flex items-start gap-2 text-[13px] leading-5 text-ink-muted">
              <Lightbulb aria-hidden size={16} className="mt-0.5 shrink-0" />
              Your video is uploaded to private cloud storage and sent to AWS AI services to make the recipe. It is not shared publicly.
            </p>
          </div>
        </aside>
      </form>
    </div>
  )
}
