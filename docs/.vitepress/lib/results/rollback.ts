import { count, fixed } from '../widgets/numbers.ts'
import { labelOf } from './rollback-marks.ts'

/**
 * One rollback event recorded during a search run.
 */
interface RollbackEvent {
  at: number
  depth: number
}

/**
 * One seed's search run under one rollback range.
 */
export interface RollbackRun {
  deepest: number
  rollbacks: readonly RollbackEvent[]
}

/**
 * One flag's raw press counts across the two rollback ranges, doubling first.
 */
interface RollbackFlagInput {
  event: string
  presses: readonly [readonly (number | null)[], readonly (number | null)[]]
}

/**
 * A measured comparison of doubling a group's rollback range against keeping
 * `--search.rollback` fixed over the same seeds.
 */
export interface RollbackComparison {
  end: number
  flags: readonly RollbackFlagInput[]
  goal: string
  range: readonly [number, number]
  runs: readonly [readonly RollbackRun[], readonly RollbackRun[]]
  seeds: readonly number[]
}

/**
 * One rollback range shown side by side beside its theme classes.
 */
export interface RollbackSetting {
  id: 'doubling' | 'fixed'
  ink: string
  short: string
  text: string
}

/**
 * One laid flag beside its Gehan probability of sooner and exact one-sided
 * p-value.
 */
export interface RollbackFlag {
  chance: number
  event: string
  p: number
  presses: readonly [readonly (number | null)[], readonly (number | null)[]]
  set: readonly [number, number]
  short: string
}

/**
 * The verdict on the comparison's goal flag.
 */
interface RollbackVerdict {
  chance: string
  died: boolean
  kept: boolean
  p: string
  title: string
}

/**
 * A seed's rollbacks and deepest depth under each range up to a cursor.
 */
export type RollbackCounts = readonly [readonly [number, number], readonly [number, number]]

/**
 * Everything the rollback race widget draws for one comparison.
 */
export interface RollbackLayout {
  deepest: number
  end: number
  flags: readonly RollbackFlag[]
  goal: RollbackFlag
  least: number
  most: number
  runs: readonly [readonly RollbackRun[], readonly RollbackRun[]]
  seeds: readonly number[]
  settings: readonly [RollbackSetting, RollbackSetting]
  ticks: readonly number[]
  verdict: RollbackVerdict
}

const ALPHA = 0.05

/**
 * Scrub steps along the log scale of presses and full play duration in ms.
 */
export const RACE = { length: 9000, steps: 600 } as const
export const TRACK = { gap: 13, left: 30, right: 34, top: 8 } as const
export const PHONE = { gap: 20, off: 4, under: 480 } as const

function sooner(a: number | null, b: number | null): number {
  if (a === null && b === null) return 0
  if (a === null) return -1
  if (b === null) return 1
  return Math.sign(b - a)
}

function gehanScore(x: readonly (number | null)[], y: readonly (number | null)[]): number {
  let sum = 0
  for (const a of x) for (const b of y) sum += sooner(a, b)
  return sum
}

function choices(n: number, k: number, from = 0): number[][] {
  if (k === 0) return [[]]
  const out: number[][] = []
  for (let i = from; i <= n - k; i += 1) {
    for (const rest of choices(n, k - 1, i + 1)) out.push([i, ...rest])
  }
  return out
}

function exactP(x: readonly (number | null)[], y: readonly (number | null)[]): number {
  const all = [...x, ...y]
  const seen = gehanScore(x, y)
  const labels = choices(all.length, x.length)
  let extreme = 0
  for (const pick of labels) {
    const picked = new Set(pick)
    const left = pick.map((i) => all[i]!)
    const right = all.filter((_, i) => !picked.has(i))
    if (gehanScore(left, right) >= seen) extreme += 1
  }
  return extreme / labels.length
}

/**
 * Sets a count of presses short, in thousands or millions, or an en-dash where
 * no run set the flag.
 */
export function pressesText(value: number | null): string {
  if (value === null) return '–'
  if (value >= 1_000_000) return `${fixed(value / 1_000_000, 2)}M`
  if (value >= 1000) return `${count(Math.round(value / 1000))}K`
  return count(Math.round(value))
}

/**
 * The presses position `at` of the scrub control stands at along the log scale
 * from `least` to `end`.
 */
export function pressesAt(at: number, least: number, end: number, steps: number = RACE.steps): number {
  return at >= steps ? end : least * (end / least) ** (at / steps)
}

/**
 * The share of the log scale from `least` to `end` presses that `presses`
 * stands at, clamped within `[0, 1]`, or 1 where `end` does not exceed `least`.
 */
export function shareOf(presses: number, least: number, end: number): number {
  if (end <= least) return 1
  const raw = Math.log(presses / least) / Math.log(end / least)
  return Math.max(0, Math.min(1, raw))
}

/**
 * Where `presses` sits along a track `width` wide, parked in the `NOT SET`
 * lane at the right end where the run never set the flag.
 */
export function xOf(presses: number | null, width: number, least: number, end: number): number {
  if (presses === null) return width - TRACK.right / 2
  return TRACK.left + (width - TRACK.left - TRACK.right) * shareOf(presses, least, end)
}

/**
 * Whether `flag` clears the threshold on its own: its one-sided p-value, that
 * the doubling range sets it sooner, is at or under `ALPHA`.
 */
export const keptOf = (flag: RollbackFlag): boolean => flag.p <= ALPHA

/**
 * Seed `k`'s rollbacks and deepest depth under each range, counting only those
 * at or before `upTo` presses.
 */
export function countsOf(
  runs: readonly [readonly RollbackRun[], readonly RollbackRun[]],
  k: number,
  upTo: number = Infinity
): RollbackCounts {
  return [0, 1].map((s) => {
    const seen = runs[s]![k]!.rollbacks.filter((each) => each.at <= upTo)
    const deepest = seen.reduce((most, each) => Math.max(most, each.depth), 0)
    return [seen.length, deepest] as const
  }) as unknown as RollbackCounts
}

/**
 * Computes one flag's Gehan chance of sooner, exact one-sided p-value, and set
 * counts.
 */
function flagOf({ event, presses }: RollbackFlagInput): RollbackFlag {
  const [doubling, fixedRange] = presses
  const pairs = doubling.length * fixedRange.length
  let wins = 0
  let ties = 0
  for (const a of doubling) {
    for (const b of fixedRange) {
      const cmp = sooner(a, b)
      if (cmp === 1) wins += 1
      else if (cmp === 0) ties += 1
    }
  }
  return {
    chance: (wins + ties / 2) / pairs,
    event: event,
    p: exactP(doubling, fixedRange),
    presses: presses,
    set: [doubling.filter((at) => at !== null).length, fixedRange.filter((at) => at !== null).length],
    short: labelOf(event).short
  }
}

/**
 * Summarizes the keep-or-not verdict on `goal` given whether any group died.
 */
function verdictOf(goal: RollbackFlag, died: boolean, range: readonly [number, number]): RollbackVerdict {
  const [low, high] = range
  const kept = died && keptOf(goal)
  const chance = `${fixed(goal.chance * 100, 0)}%`
  const p = fixed(goal.p, 3)
  const decision = kept ? 'Keep the doubling' : `Keep ${low} to ${high}`
  const title = died
    ? `${labelOf(goal.event).title} sooner ${chance}, p\u00A0${p}: ${decision}`
    : `No group died: ${decision}`
  return { chance, died, kept, p, title }
}

/**
 * Chooses clean round log-scale axis ticks between `least` and `end`.
 */
function ticksOf(least: number, end: number): number[] {
  return [least, 100_000, 300_000].filter((tick, i) => i === 0 || (tick > least && tick < end * 0.85))
}

/**
 * Builds the complete layout and statistics the rollback race widget draws
 * from `comparison`, or returns `null` when no comparison is present. Throws
 * where a range's runs or a flag's press counts do not number one for each seed,
 * or where a rollback or a press count falls past `end`.
 */
export function rollbackOf(comparison: RollbackComparison | null): RollbackLayout | null {
  if (comparison === null || comparison.flags.length === 0 || comparison.seeds.length === 0) return null

  const seeds = comparison.seeds.length
  const lists = [...comparison.runs, ...comparison.flags.flatMap((flag) => flag.presses)]
  if (lists.some((list) => list.length !== seeds)) {
    throw new Error(`Each rollback range needs one run and one press count for each of the ${seeds} seeds`)
  }

  const made = comparison.runs.flat().flatMap((run) => run.rollbacks.map((each) => each.at))
  const set = comparison.flags.flatMap((flag) => flag.presses.flat())
  if ([...made, ...set].some((at) => at !== null && at > comparison.end)) {
    throw new Error(`Each rollback and press count needs to fall within the ${comparison.end} presses`)
  }

  const [low, high] = comparison.range
  const flags = comparison.flags.map((flag) => flagOf(flag))
  const goal = flags.find((flag) => flag.event === comparison.goal) ?? flags.at(-1)!
  const allRuns = [...comparison.runs[0], ...comparison.runs[1]]
  const most = allRuns.reduce((best, run) => Math.max(best, run.rollbacks.length), 0)
  const deepest = allRuns.reduce((best, run) => Math.max(best, run.deepest), 0)
  const earliest = flags
    .flatMap((flag) => [...flag.presses[0], ...flag.presses[1]])
    .filter((at): at is number => at !== null && at > 0)
    .reduce((best, at) => Math.min(best, at), 10_000)
  const round = Math.max(100, Math.floor(earliest / 1000) * 1000 || 100)
  const least = Math.min(10_000, round, Math.max(1, comparison.end / 2))

  return {
    deepest: deepest,
    end: comparison.end,
    flags: flags,
    goal: goal,
    least: least,
    most: most,
    runs: comparison.runs,
    seeds: comparison.seeds,
    settings: [
      { id: 'doubling', ink: 'text-denim-mark', short: 'DOUBLING', text: 'text-denim-text' },
      { id: 'fixed', ink: 'text-quiet', short: `FIXED ${low}–${high}`, text: 'text-quiet' }
    ],
    ticks: ticksOf(least, comparison.end),
    verdict: verdictOf(goal, most > 0, comparison.range)
  }
}
