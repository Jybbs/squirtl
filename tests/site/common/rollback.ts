import type { RollbackComparison } from '../../../docs/.vitepress/lib/results/rollback.ts'

/**
 * A five-seed rollback comparison where the doubling range sets the Pokédex
 * sooner across all five seeds while three fixed runs never set it.
 */
export const COMPARISON: RollbackComparison = {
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
