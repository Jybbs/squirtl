import type { MarkdownRenderer } from 'vitepress'

import { foldCursors }     from './folds.ts'
import { footnotes }       from './footnotes.ts'
import { githubMath }      from './math.ts'
import { frontPage }       from './story.ts'
import { scrollingTables } from './tables.ts'
import { sectionWidgets }  from './widgets.ts'

/**
 * Adds the site's own rules to the Markdown renderer VitePress builds, the
 * cursor each fold's summary opens on, the phones the footnotes render as, the
 * mapping of GitHub's math onto the math plugin, the front page's layout, the
 * block each table scrolls in, and the widget closing each part of a section's
 * page that carries one.
 */
export function markdownRules(md: MarkdownRenderer) {
  foldCursors(md)
  footnotes(md)
  githubMath(md)
  frontPage(md)
  scrollingTables(md)
  sectionWidgets(md)
}
