// @vitest-environment happy-dom
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import { type RollbackComparison } from '../../../../../docs/.vitepress/lib/results/rollback.ts'
import { ResultsRollback } from '../../../../../docs/.vitepress/theme/components/results/rollback.tsx'

/**
 * One seed whose doubling range sets the flag on the last press compared, where
 * both ranges also roll back.
 */
const END = 1_000_011
const RUN = { deepest: 4, rollbacks: [{ at: END, depth: 4 }] }

const COMPARISON: RollbackComparison = {
  end: END,
  flags: [{ event: 'EVENT_GOT_POKEDEX', presses: [[END], [null]] }],
  goal: 'EVENT_GOT_POKEDEX',
  range: [1, 3],
  runs: [[RUN], [RUN]],
  seeds: [1]
}

describe('ResultsRollback flag set on the last press', () => {
  it('lands the run that set it and counts it, parking the other as not set', () => {
    const row = mount(ResultsRollback, { props: { comparison: COMPARISON } }).get('.results-rollback-flag')

    expect([
      row.findAll('circle').map((circle) => circle.attributes('cx')),
      row.findAll('.results-rollback-land').length,
      row.findAll('[stroke-dasharray]').length,
      row.findAll('.results-rollback-stats .whitespace-nowrap').map((set) => set.text())
    ]).toStrictEqual([['654', '671'], 1, 0, ['DOUBLING 1 OF 1', 'FIXED 0 OF 1']])
  })
})
