import vueJsx                           from '@vitejs/plugin-vue-jsx'
import path                             from 'node:path'
import { configDefaults, defineConfig } from 'vitest/config'
import type { Reporter, Vitest }        from 'vitest/node'

import { projectFacts }                 from '../lib/config/manifest.ts'
import { cacheDir, docsDir, repoRoot }  from '../lib/config/paths.ts'

const { gate } = projectFacts(import.meta.url)

/**
 * Fails a run over every case on a skipped or todo case, which a task skipping its next run would
 * hide, whereas a run narrowed by a name, a line, an id, or a tag skips the rest on purpose.
 */
const failSkips = (): Reporter => {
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

export default defineConfig({
  cacheDir : cacheDir(import.meta.url, 'vitest'),
  plugins  : [
    vueJsx(),
    { name: 'fail-skips', configureVitest: ({ vitest }) => { vitest.config.reporters.push(failSkips()) } }
  ],
  server   : { fs: { allow: [repoRoot(import.meta.url)] } },
  test     : {
    css                 : { include: [/\?raw$/u] },
    dir                 : path.join(repoRoot(import.meta.url), 'tests', 'site'),
    expect              : { requireAssertions: true },
    include             : ['**/*.test.ts'],
    pool                : 'threads',
    resolveSnapshotPath : (testPath, extension) => testPath + extension,
    restoreMocks        : true,
    root                : docsDir(import.meta.url),
    sequence            : { shuffle: true },
    // Vitest 5.1's default under `browser.enabled`, three times the 5,000 ms it sets otherwise.
    testTimeout         : 15_000,
    unstubEnvs          : true,
    unstubGlobals       : true,

    coverage: {
      exclude          : ['**/*.data.ts'],
      include          : ['.vitepress/lib/**/*.ts', '.vitepress/theme/**/*.{ts,tsx}'],
      provider         : 'v8',
      reportOnFailure  : true,
      reportsDirectory : cacheDir(import.meta.url, 'coverage/site'),
      thresholds       : { branches: gate, functions: gate, lines: gate, statements: gate }
    },

    forceRerunTriggers: [
      ...configDefaults.forceRerunTriggers, '**/.vitepress/lib/rendered/theme.css', '**/bun.lock',
      '**/pyproject.toml'
    ],

    reporters: process.env.GITHUB_ACTIONS
             ? ['default', ['github-actions', { jobSummary: { enabled: false } }]]
             : ['default'],

    setupFiles: [
      '../tests/site/common/browser.ts', '../tests/site/common/clock.ts', '../tests/site/common/matchers.ts'
    ]
  }
})
