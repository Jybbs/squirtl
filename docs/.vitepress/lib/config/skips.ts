import type { Reporter, Vitest } from 'vitest/node'

/**
 * Fails a run over every case on a skipped or todo case, which a task skipping its next run would
 * hide, whereas a run narrowed by a name, a line, an id, or a tag skips the rest on purpose.
 */
export const failSkips = (): Reporter => {
  let vitest  : Vitest
  let partial = false
  return {
    onInit(context) { vitest = context },
    onTestRunStart(specifications) {
      partial = Boolean(vitest.getGlobalTestNamePattern()) || specifications.some(spec =>
        spec.testLines?.length || spec.testNamePattern || spec.testIds?.length || spec.testNames?.length
        || spec.testTagsFilter?.length)
    },
    onTestCaseResult(testCase) {
      if (!partial && testCase.result().state === 'skipped') process.exitCode = 1
    }
  }
}
