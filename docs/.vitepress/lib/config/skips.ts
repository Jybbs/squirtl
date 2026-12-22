import type { Reporter, Vitest } from 'vitest/node'

/**
 * Fails a run on a skipped or todo case. A filter omits cases without attempting them, while a
 * selected case calling `ctx.skip()` records an attempt even on a filtered run.
 */
export const failSkips = (): Reporter => {
  let vitest: Vitest
  let partial = false
  return {
    onInit(context) {
      vitest = context
    },
    onTestRunStart(specifications) {
      partial =
        Boolean(vitest.getGlobalTestNamePattern() || vitest.config.tagsFilter?.length) ||
        specifications.some(
          (spec) =>
            spec.testLines?.length ||
            spec.testNamePattern ||
            spec.testIds?.length ||
            spec.testNames?.length ||
            spec.testTagsFilter?.length
        )
    },
    onTestCaseResult(testCase) {
      if (testCase.result().state === 'skipped' && (!partial || testCase.attempts().length > 0)) {
        process.exitCode = 1
      }
    }
  }
}
