import { describe, expect, it } from 'vitest'

import {
  RACE,
  type RollbackComparison,
  countsOf,
  keptOf,
  pressesAt,
  pressesText,
  rollbackOf,
  shareOf,
  xOf
} from '../../../../docs/.vitepress/lib/results/rollback.ts'
import { blueAt, markOf } from '../../../../docs/.vitepress/lib/results/rollback-marks.ts'

/**
 * A five-seed rollback comparison where the doubling range sets the Pokédex
 * sooner across all five seeds while three fixed runs never set it.
 */
const COMPARISON: RollbackComparison = {
  end: 1_200_000,
  flags: [
    {
      event: 'EVENT_OAK_APPEARED_IN_PALLET',
      presses: [
        [12_000, 15_000, 13_000, 12_000, 16_000],
        [11_000, 14_000, 13_000, 13_000, 15_000]
      ]
    },
    {
      event: 'EVENT_FOLLOWED_OAK_INTO_LAB',
      presses: [
        [46_000, 55_000, 61_000, 50_000, 80_000],
        [48_000, 60_000, 66_000, 52_000, 84_000]
      ]
    },
    {
      event: 'EVENT_OAK_ASKED_TO_CHOOSE_MON',
      presses: [
        [80_000, 96_000, 110_000, 88_000, 140_000],
        [90_000, 120_000, 150_000, 104_000, 170_000]
      ]
    },
    {
      event: 'EVENT_GOT_STARTER',
      presses: [
        [140_000, 170_000, 210_000, 160_000, 260_000],
        [150_000, 230_000, 300_000, 190_000, 380_000]
      ]
    },
    {
      event: 'EVENT_BATTLED_RIVAL_IN_OAKS_LAB',
      presses: [
        [200_000, 260_000, 330_000, 250_000, 420_000],
        [240_000, 360_000, 500_000, 300_000, 610_000]
      ]
    },
    {
      event: 'EVENT_GOT_OAKS_PARCEL',
      presses: [
        [420_000, 560_000, 700_000, 600_000, 900_000],
        [620_000, 880_000, null, 760_000, null]
      ]
    },
    {
      event: 'EVENT_GOT_POKEDEX',
      presses: [
        [640_000, 760_000, 880_000, 820_000, 1_060_000],
        [980_000, null, null, 1_150_000, null]
      ]
    }
  ],
  goal: 'EVENT_GOT_POKEDEX',
  range: [1, 3],
  runs: [
    [
      {
        deepest: 12,
        rollbacks: [
          { at: 40_000, depth: 3 },
          { at: 200_000, depth: 12 }
        ]
      },
      { deepest: 6, rollbacks: [{ at: 50_000, depth: 6 }] },
      { deepest: 24, rollbacks: [{ at: 60_000, depth: 24 }] },
      { deepest: 6, rollbacks: [{ at: 70_000, depth: 6 }] },
      { deepest: 12, rollbacks: [{ at: 80_000, depth: 12 }] }
    ],
    [
      {
        deepest: 3,
        rollbacks: [
          { at: 30_000, depth: 2 },
          { at: 90_000, depth: 3 },
          { at: 150_000, depth: 3 }
        ]
      },
      { deepest: 3, rollbacks: [{ at: 50_000, depth: 3 }] },
      { deepest: 3, rollbacks: [{ at: 60_000, depth: 3 }] },
      { deepest: 3, rollbacks: [{ at: 70_000, depth: 3 }] },
      { deepest: 3, rollbacks: [{ at: 80_000, depth: 3 }] }
    ]
  ],
  seeds: [1, 2, 3, 4, 5]
}

describe('rollbackOf verdicts', () => {
  it('returns null when no comparison, flags, or seeds are given', () => {
    expect([
      rollbackOf(null),
      rollbackOf({ ...COMPARISON, flags: [] }),
      rollbackOf({ ...COMPARISON, seeds: [] })
    ]).toStrictEqual([null, null, null])
  })

  it('computes the Pokédex chance, exact p-value, and keep verdict', () => {
    const laid = rollbackOf(COMPARISON)!

    expect([
      laid.verdict.kept,
      laid.verdict.died,
      laid.verdict.chance,
      laid.verdict.p,
      laid.verdict.title,
      keptOf(laid.goal),
      laid.most,
      laid.deepest
    ]).toStrictEqual([
      true,
      true,
      '96%',
      '0.008',
      'Pokédex sooner 96%, p\u00A00.008: Keep the doubling',
      true,
      3,
      24
    ])
  })

  it('keeps the fixed range when no group died under either range', () => {
    const empty = COMPARISON.seeds.map(() => ({ deepest: 0, rollbacks: [] }))
    const laid = rollbackOf({ ...COMPARISON, runs: [empty, empty] })!

    expect([laid.verdict.died, laid.verdict.kept, laid.verdict.title]).toStrictEqual([
      false,
      false,
      'No group died: Keep 1 to 3'
    ])
  })
})

describe('rollbackOf edge cases', () => {
  it('keeps the fixed range when the goal p-value does not clear 0.05', () => {
    const laid = rollbackOf({ ...COMPARISON, goal: 'EVENT_OAK_APPEARED_IN_PALLET' })!

    expect([laid.verdict.died, laid.verdict.kept, laid.verdict.title]).toStrictEqual([
      true,
      false,
      'Oak appears sooner 46%, p\u00A00.603: Keep 1 to 3'
    ])
  })

  it('formats unknown flag names and falls back to the last flag when the goal is absent', () => {
    const laid = rollbackOf({
      ...COMPARISON,
      flags: [
        {
          event: 'EVENT_CUSTOM_MILESTONE',
          presses: [
            [500, null],
            [null, 500]
          ]
        }
      ],
      goal: 'EVENT_MISSING',
      runs: [
        [
          { deepest: 2, rollbacks: [{ at: 200, depth: 2 }] },
          { deepest: 0, rollbacks: [] }
        ],
        [
          { deepest: 1, rollbacks: [{ at: 200, depth: 1 }] },
          { deepest: 0, rollbacks: [] }
        ]
      ],
      seeds: [1, 2]
    })!

    expect([laid.goal.short, laid.verdict.title, laid.least]).toStrictEqual([
      'CUSTOM MILESTONE',
      'Custom milestone sooner 50%, p\u00A00.833: Keep 1 to 3',
      100
    ])
  })
})

/**
 * The comparison narrowed to the Pokédex, set at `doubling` and `fixedRange`
 * presses.
 */
const pokedex = (
  doubling: readonly number[],
  fixedRange: readonly number[]
): RollbackComparison => ({
  ...COMPARISON,
  flags: [{ event: 'EVENT_GOT_POKEDEX', presses: [doubling, fixedRange] }]
})

describe('rollbackOf one-sided comparison', () => {
  it.each([
    {
      name: 'keeps the doubling at 21 of 25 pairs, which only a one-sided p-value clears',
      comparison: pokedex([100, 200, 300, 400, 900], [500, 600, 700, 800, 1000]),
      title: 'Pokédex sooner 84%, p\u00A00.048: Keep the doubling'
    },
    {
      name: 'keeps the fixed range where the fixed runs are sooner on every pair',
      comparison: pokedex([600, 700, 800, 900, 1000], [100, 200, 300, 400, 500]),
      title: 'Pokédex sooner 0%, p\u00A01.000: Keep 1 to 3'
    },
    {
      name: 'keeps the fixed range at a p-value between 0.05 and 0.5',
      comparison: pokedex([100, 200, 300, 750, 900], [400, 500, 700, 800, 1000]),
      title: 'Pokédex sooner 72%, p\u00A00.155: Keep 1 to 3'
    }
  ])('$name', ({ comparison, title }) => {
    expect(rollbackOf(comparison)!.verdict.title).toBe(title)
  })
})

describe('rollbackOf ticks', () => {
  it.each([
    { end: 1_200_000, ticks: [10_000, 100_000, 300_000] },
    { end: 320_000, ticks: [10_000, 100_000] },
    { end: 90_000, ticks: [10_000] }
  ])('ticks the axis short of an end of $end presses', ({ end, ticks }) => {
    expect(rollbackOf({ ...COMPARISON, end })!.ticks).toStrictEqual(ticks)
  })
})

describe('rollback scales and counts', () => {
  it('counts rollbacks and deepest depth per seed up to a press cursor', () => {
    expect([
      countsOf(COMPARISON.runs, 0, 10_000),
      countsOf(COMPARISON.runs, 0, 100_000),
      countsOf(COMPARISON.runs, 0)
    ]).toStrictEqual([
      [
        [0, 0],
        [0, 0]
      ],
      [
        [1, 3],
        [2, 3]
      ],
      [
        [2, 12],
        [3, 3]
      ]
    ])
  })

  it('maps presses along the log scale and parks uncensored vs missing runs', () => {
    expect([
      Math.round(pressesAt(0, 10_000, 1_200_000)),
      Math.round(pressesAt(RACE.steps, 10_000, 1_200_000)),
      shareOf(10_000, 10_000, 1_200_000),
      shareOf(1_200_000, 10_000, 1_200_000),
      xOf(10_000, 400, 10_000, 1_200_000),
      xOf(null, 400, 10_000, 1_200_000)
    ]).toStrictEqual([10_000, 1_200_000, 0, 1, 30, 383])
  })

  it('formats short press counts across ranges and missing values', () => {
    expect([pressesText(null), pressesText(450), pressesText(12_000), pressesText(1_200_000)]).toStrictEqual([
      '–',
      '450',
      '12K',
      '1.20M'
    ])
  })
})

describe('rollback marks', () => {
  it('draws pixel marks for every flag and Blue’s standing and walking frames', () => {
    const marks = [
      markOf('EVENT_OAK_APPEARED_IN_PALLET'),
      markOf('EVENT_FOLLOWED_OAK_INTO_LAB'),
      markOf('EVENT_GOT_STARTER'),
      markOf('EVENT_GOT_POKEDEX'),
      markOf('EVENT_UNKNOWN')
    ]
    const standing = blueAt(0, RACE.steps)
    const walking = blueAt(6, RACE.steps)
    const ended = blueAt(RACE.steps, RACE.steps)

    expect(marks.every((svg) => svg.startsWith('<svg viewBox="0 0 16 16"'))).toBe(true)
    expect([standing === ended, walking !== standing]).toStrictEqual([true, true])
  })
})
