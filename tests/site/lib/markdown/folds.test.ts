import { createMarkdownRenderer } from 'vitepress'
import { describe, expect, it }   from 'vitest'

import { foldCursors } from '../../../../docs/.vitepress/lib/markdown/folds.ts'

describe('foldCursors', () => {
  it('draws both cursors ahead of each summary, hidden from assistive technology, and leaves the fold alone', async () => {
    const md   = await createMarkdownRenderer(process.cwd(), { config: foldCursors })
    const html = await md.renderAsync('<details>\n<summary>The colors</summary>\n\nBody.\n\n</details>\n')

    expect(html).toMatch(/^<details>\n<summary><span class="fold-cursor" aria-hidden="true">/)
    expect(html).toContain('</span><span>The colors</span></summary>')
    expect(html.match(/<svg class="fold-(shut|open)"/g)).toEqual(['<svg class="fold-shut"', '<svg class="fold-open"'])
    expect(html).toContain('<p>Body.</p>')
  })

  it('draws the ▶ and the ▼ pixel for pixel from the game\'s font', async () => {
    const md   = await createMarkdownRenderer(process.cwd(), { config: foldCursors })
    const html = await md.renderAsync('<details>\n<summary>A</summary>\n</details>\n')

    expect(html).toMatchInlineSnapshot(`
      "<details>
      <summary><span class="fold-cursor" aria-hidden="true"><svg class="fold-shut" viewBox="0 0 8 8" shape-rendering="crispEdges"><rect x="1" y="1" width="2" height="1"/><rect x="1" y="2" width="3" height="1"/><rect x="1" y="3" width="4" height="1"/><rect x="1" y="4" width="5" height="1"/><rect x="1" y="5" width="4" height="1"/><rect x="1" y="6" width="3" height="1"/><rect x="1" y="7" width="2" height="1"/></svg><svg class="fold-open" viewBox="0 0 8 8" shape-rendering="crispEdges"><rect x="0" y="1" width="7" height="1"/><rect x="0" y="2" width="7" height="1"/><rect x="1" y="3" width="5" height="1"/><rect x="2" y="4" width="3" height="1"/><rect x="3" y="5" width="1" height="1"/></svg></span><span>A</span></summary>
      </details>
      "
    `)
  })
})
