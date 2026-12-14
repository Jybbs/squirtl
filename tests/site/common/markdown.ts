import { disposeMdItInstance } from 'vitepress'
import { afterAll, beforeAll } from 'vitest'

/**
 * Clears VitePress's one Markdown renderer before and after a test file, so
 * the file's first `createMarkdownRenderer` call builds from its own options
 * and the next file in the same worker finds none left behind.
 */
export function freshRenderer(): void {
  beforeAll(disposeMdItInstance)
  afterAll(disposeMdItInstance)
}
