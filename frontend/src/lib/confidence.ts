import type { Confidence } from '../types/recipe'

/** Plain-language meaning of each confidence label (playbook §5.4). No made-up percentages. */
export const CONFIDENCE_HELP: Record<Confidence, string> = {
  high: 'Clear, consistent evidence from more than one source.',
  medium: 'Useful evidence, but the amount or utensil size is uncertain.',
  low: 'Vague phrase or poor visibility — treat as a rough guide.',
}
