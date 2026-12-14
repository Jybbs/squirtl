import { disableAutoUnmount } from '@vue/test-utils'
import { afterAll, vi }       from 'vitest'

/**
 * Leaves the worker as a test file found it once the file ends, for the next
 * file the worker runs without a fresh environment. The module registry is
 * emptied, so no mock or module state a file built reaches a later file, and
 * Vue Test Utils' flag that `enableAutoUnmount` sets once per process is
 * cleared, so a later file can enable it again.
 */
afterAll(() => {
  disableAutoUnmount()
  vi.resetModules()
})
