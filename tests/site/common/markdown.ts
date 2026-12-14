import { disposeMdItInstance } from 'vitepress'
import { afterAll }            from 'vitest'

/**
 * Clears VitePress's one Markdown renderer once a test file ends, so the next
 * file in the same worker builds its own from its own options. Only the files
 * calling `freshRenderer` and `buildSidebar`, which disposes its own, build
 * one, so none stands before a file begins.
 */
export function freshRenderer(): void {
  afterAll(disposeMdItInstance)
}
