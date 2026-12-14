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
  return `<svg class="${className}" viewBox="0 0 ${TILE} ${TILE}" shape-rendering="crispEdges">`
       + `${rects.join('')}</svg>`
}

const CURSOR = [
  '<span class="fold-cursor" aria-hidden="true">',
  pixels('▶', 'fold-shut'),
  pixels('▼', 'fold-open'),
  '</span>'
].join('')

/**
 * Sets the game's menu cursor ahead of each `<summary>` a page writes, the
 * solid ▶ while its fold is shut and the ▼ once it opens, both drawn from the
 * game's font and hidden from assistive technology, with the words in a span
 * of their own, so `fold.css` swaps the two and the page stays bare HTML that
 * reads whole on GitHub.
 */
export function foldCursors(md: MarkdownRenderer) {
  md.core.ruler.push('fold-cursors', state => {
    for (const token of state.tokens) {
      if (token.type !== 'html_block') continue
      token.content = token.content.replaceAll(
        /<summary>(.*?)<\/summary>/gu,
        `<summary>${CURSOR}<span>$1</span></summary>`
      )
    }
  })
}
