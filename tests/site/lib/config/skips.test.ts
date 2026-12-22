import { afterEach, describe, expect, test } from 'vitest'

import { failSkips } from '../../../../docs/.vitepress/lib/config/skips.ts'

const skipped = { result: () => ({ state: 'skipped' }), attempts: () => [] }
const attempted = { ...skipped, attempts: () => [{ state: 'skipped' }] }
const passed = { result: () => ({ state: 'passed' }) }

/** Runs the reporter over one run of the given specifications and cases, returning the exit code. */
const exitCodeOf = (
  specifications: object[],
  cases: (typeof passed)[],
  pattern?: string,
  tagsFilter?: readonly string[]
): typeof process.exitCode => {
  const reporter = failSkips()
  reporter.onInit?.({ config: { tagsFilter }, getGlobalTestNamePattern: () => pattern } as never)
  reporter.onTestRunStart?.(specifications as never)
  for (const testCase of cases) reporter.onTestCaseResult?.(testCase as never)
  return process.exitCode
}

describe('failSkips', () => {
  const before = process.exitCode
  afterEach(() => {
    process.exitCode = before
  })

  test('fails a run over every case that skips one', () => {
    expect(exitCodeOf([{}], [passed, skipped])).toBe(1)
  })

  test('passes a run over every case where none skips', () => {
    expect(exitCodeOf([{}], [passed, passed])).toBe(before)
  })

  test('fails a selected case that skips during a filtered run', () => {
    expect(exitCodeOf([{}], [skipped, attempted], 'clock')).toBe(1)
  })

  test.for([
    ['a name pattern', [{}], 'clock', undefined],
    ['a global tag', [{}], undefined, ['slow']],
    ['a line', [{ testLines: [3] }], undefined, undefined],
    ['an id', [{ testIds: ['a'] }], undefined, undefined],
    ['a name on a specification', [{ testNamePattern: 'clock' }], undefined, undefined],
    ['a name', [{ testNames: ['a'] }], undefined, undefined],
    ['a tag', [{ testTagsFilter: ['slow'] }], undefined, undefined]
  ] as const)('passes a run narrowed by %s', ([, specifications, pattern, tags]) => {
    expect(exitCodeOf([...specifications], [passed, skipped], pattern, tags)).toBe(before)
  })
})
