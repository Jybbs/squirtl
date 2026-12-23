import EVENTS from '../rendered/events.json' with { type: 'json' }
import type { Sprite } from '../game/actors.ts'
import type { Place } from '../game/rooms.ts'
import type { Hue } from '../identity/identity.ts'
import { count, fixed } from '../widgets/numbers.ts'

export interface DrawSetting {
  hue: Hue
  id: 'draws' | 'reset'
  name: string
  short: string
}

interface SeedReach {
  half: number
  squares: number
}

export interface FlagComparison {
  chance: number
  event: string
  medians: readonly [number | null, number | null]
  p: number
  presses: readonly [readonly (number | null)[], readonly (number | null)[]]
  set: readonly [number, number]
  short: string
  sprite: Sprite
}

interface DrawsVerdict {
  chance: string
  p: string
  word: string
}

export interface DrawsInput {
  alpha?: number
  end: number
  goal: string
  half: readonly [readonly number[], readonly number[]]
  presses: Readonly<Record<string, readonly [readonly (number | null)[], readonly (number | null)[]]>>
  reached: readonly [readonly number[], readonly number[]]
  rooms: Readonly<Record<Exclude<Place, 'pallet'>, readonly [readonly number[], readonly number[]]>>
  seeds: readonly number[]
  spread: readonly [readonly number[], readonly number[]]
}

export interface DrawsComparison {
  alpha: number
  end: number
  flags: readonly FlagComparison[]
  goal: FlagComparison
  kept: boolean
  maxSeedSquares: number
  reaches: readonly [readonly SeedReach[], readonly SeedReach[]]
  rooms: DrawsInput['rooms']
  seeds: readonly number[]
  settings: readonly [DrawSetting, DrawSetting]
  spread: readonly [readonly number[], readonly number[]]
  squareMedians: readonly [number, number]
  squaresP: number
  verdict: DrawsVerdict
}

export const SETTINGS: readonly [DrawSetting, DrawSetting] = [
  { hue: 'denim', id: 'draws', name: 'Draws by rarity', short: 'DRAWS BY RARITY' },
  { hue: 'heath', id: 'reset', name: 'Reset onto the winner', short: 'RESET ONTO WINNER' }
]

export const ALPHA = 0.05

const SHORT: Readonly<Record<string, string>> = {
  EVENT_BATTLED_RIVAL_IN_OAKS_LAB: 'RIVAL BATTLE',
  EVENT_FOLLOWED_OAK_INTO_LAB: 'INTO THE LAB',
  EVENT_GOT_OAKS_PARCEL: 'OAK’S PARCEL',
  EVENT_GOT_POKEDEX: 'POKéDEX',
  EVENT_GOT_STARTER: 'STARTER',
  EVENT_OAK_APPEARED_IN_PALLET: 'OAK APPEARS',
  EVENT_OAK_ASKED_TO_CHOOSE_MON: 'ASKED TO CHOOSE'
}

const SPRITE: Readonly<Record<string, Sprite>> = {
  EVENT_BATTLED_RIVAL_IN_OAKS_LAB: 'rival',
  EVENT_FOLLOWED_OAK_INTO_LAB: 'oak',
  EVENT_GOT_OAKS_PARCEL: 'oak',
  EVENT_GOT_POKEDEX: 'oak',
  EVENT_GOT_STARTER: 'ball',
  EVENT_OAK_APPEARED_IN_PALLET: 'oak',
  EVENT_OAK_ASKED_TO_CHOOSE_MON: 'oak'
}

export const EXAMPLE_DRAWS_INPUT: DrawsInput = {
  alpha: ALPHA,
  end: 1_200_000,
  goal: 'EVENT_GOT_POKEDEX',
  half: [
    [150_000, 170_000, 190_000, 160_000, 140_000],
    [260_000, 230_000, 300_000, 250_000, 280_000]
  ],
  presses: {
    EVENT_BATTLED_RIVAL_IN_OAKS_LAB: [
      [150_000, 210_000, 280_000, 220_000, 380_000],
      [210_000, 360_000, 490_000, 290_000, 660_000]
    ],
    EVENT_FOLLOWED_OAK_INTO_LAB: [
      [38_000, 47_000, 60_000, 50_000, 82_000],
      [52_000, 70_000, 95_000, 64_000, 120_000]
    ],
    EVENT_GOT_OAKS_PARCEL: [
      [360_000, 480_000, 700_000, 560_000, 940_000],
      [580_000, 900_000, null, 790_000, null]
    ],
    EVENT_GOT_POKEDEX: [
      [610_000, 720_000, 800_000, 870_000, 1_040_000],
      [1_080_000, null, null, null, null]
    ],
    EVENT_GOT_STARTER: [
      [100_000, 140_000, 175_000, 150_000, 250_000],
      [140_000, 240_000, 320_000, 200_000, 450_000]
    ],
    EVENT_OAK_APPEARED_IN_PALLET: [
      [11_000, 14_000, 13_000, 12_000, 15_000],
      [12_000, 18_000, 15_000, 13_000, 20_000]
    ],
    EVENT_OAK_ASKED_TO_CHOOSE_MON: [
      [64_000, 80_000, 98_000, 85_000, 140_000],
      [90_000, 120_000, 160_000, 110_000, 200_000]
    ]
  },
  reached: [
    [612, 655, 540, 630, 701],
    [402, 455, 380, 431, 396]
  ],
  rooms: {
    bedroom: [
      [0.92, 0.99, 0.89, 0.97, 1],
      [0.88, 0.95, 0.85, 0.93, 0.98]
    ],
    house: [
      [0.9, 0.97, 0.87, 0.95, 1],
      [0.82, 0.89, 0.79, 0.87, 0.92]
    ],
    lab: [
      [0.85, 0.92, 0.82, 0.9, 0.95],
      [0.58, 0.65, 0.55, 0.63, 0.68]
    ]
  },
  seeds: [1, 2, 3, 4, 5],
  spread: [
    [9, 12, 7, 11, 14],
    [2, 4, 1, 3, 2]
  ]
}

/**
 * Orders two censored times: `1` where `a` arrives sooner, `-1` where later,
 * and `0` where both runs ended without setting the flag.
 */
export function sooner(a: number | null, b: number | null): number {
  if (a === null && b === null) return 0
  if (a === null) return -1
  if (b === null) return 1
  return Math.sign(b - a)
}

/**
 * Computes the Gehan score of `x` against `y` across every pair of seeds.
 */
export function gehanScore(x: readonly (number | null)[], y: readonly (number | null)[]): number {
  return x.reduce<number>((sum, a) => sum + y.reduce<number>((inner, b) => inner + sooner(a, b), 0), 0)
}

function choices(n: number, k: number, from = 0): number[][] {
  if (k === 0) return [[]]
  const out: number[][] = []
  for (let i = from; i <= n - k; i++) {
    for (const rest of choices(n, k - 1, i + 1)) out.push([i, ...rest])
  }
  return out
}

/**
 * Computes the exact one-sided permutation p-value of `x` arriving sooner than
 * `y`, the share of relabelings of the combined runs scoring at least as high
 * as the observed one.
 */
export function permutationP(x: readonly (number | null)[], y: readonly (number | null)[]): number {
  const all = [...x, ...y]
  const seen = gehanScore(x, y)
  const labels = choices(all.length, x.length)
  const extreme = labels.filter((pick) => {
    const left = pick.map((i) => all[i]!)
    const right = all.filter((_, i) => !pick.includes(i))
    return gehanScore(left, right) >= seen
  })
  return extreme.length / labels.length
}

/**
 * Computes the lowest value that half the values are at or under, a `null`
 * ranking last, or `null` where fewer than half hold a number.
 */
export function medianOf(values: readonly (number | null)[]): number | null {
  const ordered = values.toSorted((a, b) => (a ?? Infinity) - (b ?? Infinity))
  return ordered[Math.ceil(ordered.length / 2) - 1] ?? null
}

/**
 * Formats a count of presses in short uppercase thousands or millions.
 */
export function pressesText(value: number | null): string {
  if (value === null) return '–'
  return value >= 1_000_000 ? `${fixed(value / 1_000_000, 2)}M` : `${count(Math.round(value / 1000))}K`
}

/**
 * Maps a `[0, 1000]` slider value onto a non-linear press count.
 */
export function sliderToPresses(value: number, end: number): number {
  if (value <= 0) return 0
  if (value >= 1000) return end
  return Math.round(end * (value / 1000) ** 1.55)
}

/**
 * Maps a press count in `[0, end]` back onto the `[0, 1000]` slider scale.
 */
export function pressesToSlider(presses: number, end: number): number {
  if (presses <= 0) return 0
  if (presses >= end) return 1000
  return Math.round(1000 * (presses / end) ** (1 / 1.55))
}

function buildFlag(name: string, input: DrawsInput): FlagComparison {
  const [draws, reset] = input.presses[name]!
  const pairs = draws.length * reset.length
  const wins = draws.reduce<number>((sum, a) => sum + reset.filter((b) => sooner(a, b) === 1).length, 0)
  const ties = draws.reduce<number>((sum, a) => sum + reset.filter((b) => sooner(a, b) === 0).length, 0)
  return {
    chance: (wins + ties / 2) / pairs,
    event: name,
    medians: [medianOf(draws), medianOf(reset)],
    p: permutationP(draws, reset),
    presses: [draws, reset],
    set: [draws.filter((at) => at !== null).length, reset.filter((at) => at !== null).length],
    short: SHORT[name]!,
    sprite: SPRITE[name]!
  }
}

/**
 * Builds the full comparison dynamically from `EVENTS` and `input`.
 */
export function buildComparison(input: DrawsInput): DrawsComparison {
  const alpha = input.alpha ?? ALPHA
  const flags = EVENTS.map(({ name }) => buildFlag(name, input))
  const goal = flags.find((flag) => flag.event === input.goal) ?? flags.at(-1)!
  const reaches: readonly [readonly SeedReach[], readonly SeedReach[]] = [
    input.seeds.map((_, k) => ({ half: input.half[0][k]!, squares: input.reached[0][k]! })),
    input.seeds.map((_, k) => ({ half: input.half[1][k]!, squares: input.reached[1][k]! }))
  ]
  const squareMedians: readonly [number, number] = [
    medianOf(reaches[0].map((each) => each.squares))!,
    medianOf(reaches[1].map((each) => each.squares))!
  ]
  const squaresP = permutationP(
    reaches[0].map((each) => -each.squares),
    reaches[1].map((each) => -each.squares)
  )
  const kept = goal.p <= alpha
  const maxSeedSquares = Math.max(
    ...reaches[0].map((each) => each.squares),
    ...reaches[1].map((each) => each.squares)
  )

  return {
    alpha,
    end: input.end,
    flags,
    goal,
    kept,
    maxSeedSquares,
    reaches,
    rooms: input.rooms,
    seeds: input.seeds,
    settings: SETTINGS,
    spread: input.spread,
    squareMedians,
    squaresP,
    verdict: {
      chance: `${fixed(goal.chance * 100, 0)}%`,
      p: fixed(goal.p, 3),
      word: kept ? 'KEEP THE DRAWS' : 'KEEP THE RESET'
    }
  }
}

export const DEFAULT_DRAWS: DrawsComparison = buildComparison(EXAMPLE_DRAWS_INPUT)
