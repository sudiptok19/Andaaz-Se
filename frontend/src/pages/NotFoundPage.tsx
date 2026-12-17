import { ButtonLink } from '../components/brutalist/Button'

export function NotFoundPage() {
  return (
    <div className="flex max-w-xl flex-col items-start gap-4">
      <h1 className="text-display-m md:text-display">This page isn’t in the cookbook.</h1>
      <p className="text-ink-muted">The link may be old, or the recipe may have been deleted.</p>
      <ButtonLink to="/" variant="primary">
        Back to the kitchen
      </ButtonLink>
    </div>
  )
}
