export type CookCommand = 'next' | 'back' | 'repeat'

/**
 * Spoken words that move cook mode, in English, Hinglish and Hindi script.
 * "back" is checked first so "go back" never reads as anything else.
 */
const COMMANDS: [CookCommand, RegExp][] = [
  ['back', /\b(back|previous|pichla|pichhla|peeche|pichhe|piche)\b|पीछे|पिछला/],
  ['next', /\b(next|aage|aagey|agla|agle|forward)\b|आगे|अगला|अगले/],
  ['repeat', /\b(repeat|again|dobara|dubara|replay)\b|दोबारा|फिर से/],
]

/** Longer utterances are ignored, so talk in the kitchen (or the cook's own video) doesn't turn pages. */
const MAX_WORDS = 3

export function parseCookCommand(text: string): CookCommand | null {
  const t = text.toLowerCase().trim()
  if (!t || t.split(/\s+/).length > MAX_WORDS) return null
  for (const [command, pattern] of COMMANDS) if (pattern.test(t)) return command
  return null
}
