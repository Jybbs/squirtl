import type { MarkdownRenderer } from 'vitepress'

import { type Glyph, runsAt, TILE } from '../game/text.ts'

/**
 * Draws `glyph` from the game's font as an inline SVG of one rectangle per run
 * of set pixels, filled in the text's color.
 */
function pixels(glyph: Glyph, className: string): string {
  const rects = runsAt(glyph).map(
    ({ width, x, y }) => `<rect x="${x}" y="${y}" width="${width}" height="1"/>`
  )
  return (
    `<svg class="${className}" viewBox="0 0 ${TILE} ${TILE}" shape-rendering="crispEdges">` +
    `${rects.join('')}</svg>`
  )
}

const CURSOR = [
  '<span class="fold-cursor" aria-hidden="true">',
  pixels('▶', 'fold-shut'),
  pixels('▼', 'fold-open'),
  '</span>'
].join('')

const RULE = '<span class="fold-rule" aria-hidden="true"></span>'

const TAG = /<details(?:\s[^>]*)?>|<summary>(.*?)<\/summary>|<\/details>/gu

/**
 * Sets the game's menu cursor ahead of each `<summary>` a page writes, the
 * solid ▶ while its fold is shut and the ▼ once it opens, both drawn from the
 * game's font and hidden from assistive technology, followed by the words in a
 * span of their own and a hidden trailing hairline rule, and wraps each fold's
 * content in `<div class="fold-body">` so `fold.css` swaps the cursor and drops
 * a Denim margin rail beneath it while the page stays bare HTML that reads
 * whole on GitHub.
 */
export function foldCursors(md: MarkdownRenderer) {
  md.core.ruler.push('fold-cursors', (state) => {
    const folds: boolean[] = []
    for (const token of state.tokens) {
      if (token.type !== 'html_block') continue
      token.content = token.content.replaceAll(TAG, (match, label?: string) => {
        if (match.startsWith('<details')) {
          folds.push(false)
          return match
        }
        if (label !== undefined) {
          const summary = `<summary>${CURSOR}<span class="fold-label">${label}</span>${RULE}</summary>`
          if (folds.length > 0 && !folds.at(-1)) {
            folds[folds.length - 1] = true
            return `${summary}<div class="fold-body">`
          }
          return summary
        }
        return folds.pop() ? '</div></details>' : match
      })
    }
  })
}
