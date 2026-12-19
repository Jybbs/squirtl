import { createMarkdownRenderer } from 'vitepress'
import { describe, expect, it }   from 'vitest'

import { foldCursors }   from '../../../../docs/.vitepress/lib/markdown/folds.ts'
import { freshRenderer } from '../../common/markdown.ts'

freshRenderer()

const svg = (name: string, runs: string) =>
  `<svg class="fold-${name}" viewBox="0 0 8 8" shape-rendering="crispEdges">${runs}</svg>`

const NESTED = [
  '<details>\n<summary>A</summary>\n',
  '<details>\n<summary>B</summary>\n',
  'x\n',
  '</details>\n',
  '</details>\n'
].join('\n')

describe('foldCursors', () => {
  it('draws hidden cursors, a trailing rule, and a body rail wrapper for each fold', async () => {
    const md   = await createMarkdownRenderer(process.cwd(), { config: foldCursors })
    const html = await md.renderAsync('<details>\n<summary>The colors</summary>\n\nBody.\n\n</details>\n')

    expect(html).toMatch(/^<details>\n<summary><span class="fold-cursor" aria-hidden="true">/u)
    expect(html).toContain(
      '</span><span class="fold-label">The colors</span>'
      + '<span class="fold-rule" aria-hidden="true"></span></summary><div class="fold-body">'
    )
    expect(html.match(/<svg class="fold-(shut|open)"/gu)).toEqual([
      '<svg class="fold-shut"',
      '<svg class="fold-open"'
    ])
    expect(html).toContain('<p>Body.</p>\n</div></details>')
  })

  it.each([
    ['one fold per block', '<details>\n<summary>A</summary>\n\nx\n\n</details>\n\n'.repeat(2), 2, 2],
    ['an open fold', '<details open>\n<summary>A</summary>\n\nx\n\n</details>\n', 1, 1],
    ['nested folds', NESTED, 2, 2],
    [
      'a second summary inside one fold',
      '<details>\n<summary>A</summary>\n<summary>B</summary>\n</details>\n',
      2,
      1
    ],
    ['two summaries in one block', '<summary>A</summary>\n<summary>B</summary>\n', 2, 0],
    ['a block with no summary', '<details>\nA\n</details>\n', 0, 0],
    ['a summary shown in a code fence', '```html\n<summary>A</summary>\n```\n', 0, 0]
  ])('draws a cursor and body wrapper for %s', async (_, source, cursors, bodies) => {
    const md   = await createMarkdownRenderer(process.cwd(), { config: foldCursors })
    const html = await md.renderAsync(source)

    expect(html.split('fold-cursor')).toHaveLength(cursors + 1)
    expect(html.split('<div class="fold-body">')).toHaveLength(bodies + 1)
    expect(html.split('</div></details>')).toHaveLength(bodies + 1)
  })

  it('draws the ▶ and the ▼ pixel for pixel from the game\'s font', async () => {
    const md   = await createMarkdownRenderer(process.cwd(), { config: foldCursors })
    const html = await md.renderAsync('<details>\n<summary>A</summary>\n</details>\n')

    const rows = html.replaceAll(/<rect x="(\d+)" y="(\d+)" width="(\d+)" height="1"\/>/gu, '[$1 $2 $3]')

    expect(rows).toContain(svg('shut', '[1 1 2][1 2 3][1 3 4][1 4 5][1 5 4][1 6 3][1 7 2]'))
    expect(rows).toContain(svg('open', '[0 1 7][0 2 7][1 3 5][2 4 3][3 5 1]'))
  })
})
