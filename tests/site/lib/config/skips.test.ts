import { afterEach, describe, expect, test } from 'vitest'

import { failSkips } from '../../../../docs/.vitepress/lib/config/skips.ts'

const skipped = { result: () => ({ state: 'skipped' }) }
const passed  = { result: () => ({ state: 'passed' }) }

/** Runs the reporter over one run of the given specifications and cases, returning the exit code. */
const exitCodeOf = (
  specifications: object[], cases: typeof skipped[], pattern?: string
): typeof process.exitCode => {
  const reporter = failSkips()
  reporter.onInit?.({ getGlobalTestNamePattern: () => pattern } as never)
  reporter.onTestRunStart?.(specifications as never)
  for (const testCase of cases) reporter.onTestCaseResult?.(testCase as never)
  return process.exitCode
}

describe('failSkips', () => {
  const before = process.exitCode
  afterEach(() => { process.exitCode = before })

  test('fails a run over every case that skips one', () => {
    expect(exitCodeOf([{}], [passed, skipped])).toBe(1)
  })

  test('passes a run over every case where none skips', () => {
    expect(exitCodeOf([{}], [passed, passed])).toBe(before)
  })

  test.for([
    ['a name pattern', [{}], 'clock'],
    ['a line', [{ testLines: [3] }], undefined],
    ['an id', [{ testIds: ['a'] }], undefined],
    ['a name', [{ testNames: ['a'] }], undefined],
    ['a tag', [{ testTagsFilter: ['slow'] }], undefined]
  ] as const)('passes a run narrowed by %s', ([, specifications, pattern]) => {
    expect(exitCodeOf([...specifications], [passed, skipped], pattern)).toBe(before)
  })
})
