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
import { COMPARISON } from '../../common/rollback.ts'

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
  doubling: readonly (number | null)[],
  fixedRange: readonly (number | null)[]
): RollbackComparison => ({
  ...COMPARISON,
  flags: [{ event: 'EVENT_GOT_POKEDEX', presses: [doubling, fixedRange] }]
})

/**
 * One run for each seed that never rolled back.
 */
const still = COMPARISON.seeds.map(() => ({ deepest: 0, rollbacks: [] }))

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

describe('rollbackOf unequal lists', () => {
  const [doubling, fixedRange] = COMPARISON.runs
  const five = [1000, 2000, 3000, 4000, 5000]
  const four = five.slice(1)

  it.each([
    { name: 'a doubling run short', change: { runs: [doubling.slice(1), fixedRange] as const } },
    { name: 'a fixed run short', change: { runs: [doubling, fixedRange.slice(1)] as const } },
    {
      name: 'a doubling press count short',
      change: { flags: [{ event: 'EVENT_GOT_POKEDEX', presses: [four, five] as const }] }
    },
    {
      name: 'a fixed press count short',
      change: { flags: [{ event: 'EVENT_GOT_POKEDEX', presses: [five, four] as const }] }
    },
    { name: 'runs and press counts past the seeds listed', change: { seeds: [1, 2, 3, 4] } },
    {
      name: 'a later flag’s press count short',
      change: {
        flags: [
          { event: 'EVENT_GOT_STARTER', presses: [five, five] as const },
          { event: 'EVENT_GOT_POKEDEX', presses: [five, four] as const }
        ]
      }
    }
  ])('refuses $name', ({ change }) => {
    expect(() => rollbackOf({ ...COMPARISON, ...change })).toThrow(
      /^Each rollback range needs one run and one press count for each of the [45] seeds$/u
    )
  })
})

describe('rollbackOf ticks', () => {
  it.each([
    { end: 1_200_000, ticks: [10_000, 100_000, 300_000] },
    { end: 320_000, ticks: [10_000, 100_000] },
    { end: 90_000, ticks: [10_000] }
  ])('ticks the axis short of an end of $end presses', ({ end, ticks }) => {
    const unset = COMPARISON.seeds.map(() => null)

    expect(rollbackOf({ ...pokedex(unset, unset), end, runs: [still, still] })!.ticks).toStrictEqual(ticks)
  })
})

describe('rollbackOf presses past the end', () => {
  const past = { deepest: 1, rollbacks: [{ at: COMPARISON.end + 1, depth: 1 }] }
  const late = COMPARISON.seeds.map(() => COMPARISON.end + 1)
  const unset = COMPARISON.seeds.map(() => null)

  it.each([
    { name: 'a doubling rollback', change: { runs: [[past, ...still.slice(1)], still] as const } },
    { name: 'a fixed rollback', change: { runs: [still, [past, ...still.slice(1)]] as const } },
    { name: 'a doubling press count', change: pokedex(late, unset) },
    {
      name: 'a later flag’s press count',
      change: { flags: [...COMPARISON.flags.slice(0, -1), ...pokedex(unset, late).flags] }
    }
  ])('refuses $name past the end', ({ change }) => {
    expect(() => rollbackOf({ ...COMPARISON, ...change })).toThrow(
      /^Each rollback and press count needs to fall within the 1200000 presses$/u
    )
  })
})

describe('rollbackOf very short races', () => {
  it.each([
    { end: 1, least: 1 },
    { end: 100, least: 50 },
    { end: 10_000, least: 5000 }
  ])('scales an end of $end presses from $least, placing a flag set there', ({ end, least }) => {
    const at = COMPARISON.seeds.map(() => end)
    const laid = rollbackOf({ ...pokedex(at, at), end, runs: [still, still] })!

    expect([laid.least, shareOf(end, laid.least, end)]).toStrictEqual([least, 1])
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
})

describe('rollback scrub', () => {
  it('ends exactly on the last press, counting a rollback made there', () => {
    const end = 1_000_011
    const run = { deepest: 4, rollbacks: [{ at: end, depth: 4 }] }
    const last = pressesAt(RACE.steps, 10_000, end)

    expect([last, countsOf([[run], [run]], 0, last)]).toStrictEqual([
      end,
      [
        [1, 4],
        [1, 4]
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
