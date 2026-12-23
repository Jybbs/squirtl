import { termMark } from '../game/actors.ts'
import EVENTS from '../rendered/events.json' with { type: 'json' }
import { count, counted } from '../widgets/numbers.ts'
import * as results from './results.ts'

/**
 * One flag of the episode from Blue's bedroom to the Pokédex, in the order
 * `Event` declares them, with its event constant, its reader-facing name and
 * place, and the pixel sprite marking it.
 */
export interface Stop {
  event: string
  mark: string
  name: string
  place: string
}

/**
 * One run of a group at its last evaluation: its seed, the episodes it played,
 * and how many of them set each flag in the order `STOPS` lists them.
 */
export interface Seeded {
  counts: readonly number[]
  episodes: number
  seed: number
}

/**
 * One group beside its per-flag episode counts, shares, per-seed counts, total
 * last-evaluation episodes, and furthest reached flag index (`-1` where no
 * episode set any flag).
 */
export interface Reached {
  counts: readonly number[]
  episodes: number
  frontier: number
  group: results.Group
  seeds: readonly Seeded[]
  shares: readonly number[]
}

/**
 * Every committed group laid out across the seven milestone flags, beside the
 * furthest reached flag index and the initial step and group selection.
 */
export interface Milestones {
  furthest: number
  groups: readonly Reached[]
  initialGroup: string
  initialStep: number
  stops: readonly Stop[]
}

/**
 * Geometry of each radial arc dial in SVG units, and the cap keeping a partial
 * high share (such as 149/150 at 99%) visibly notched apart from 100%.
 */
export const RING = {
  center: 38,
  circumference: 2 * Math.PI * 30,
  notch: 0.93,
  radius: 30,
  size: 76
} as const

/**
 * The reader-facing name and place of each flag in pret/pokered's scripts,
 * keyed by its `Event` constant name.
 */
const NAMED: Readonly<Record<string, { name: string; place: string }>> = {
  EVENT_BATTLED_RIVAL_IN_OAKS_LAB: { name: 'Battled the rival', place: 'Oak’s lab' },
  EVENT_FOLLOWED_OAK_INTO_LAB: { name: 'Followed Oak', place: 'Oak’s lab' },
  EVENT_GOT_OAKS_PARCEL: { name: 'Got Oak’s parcel', place: 'Viridian City' },
  EVENT_GOT_POKEDEX: { name: 'Got the Pokédex', place: 'Oak’s lab' },
  EVENT_GOT_STARTER: { name: 'Got the starter', place: 'Oak’s lab' },
  EVENT_OAK_APPEARED_IN_PALLET: { name: 'Oak appeared', place: 'Pallet Town' },
  EVENT_OAK_ASKED_TO_CHOOSE_MON: { name: 'Oak asked', place: 'Oak’s lab' }
}

/**
 * The seven flags from Blue's bedroom to the Pokédex, Oak marking each
 * milestone before the Pokédex and the Poké Ball marking the Pokédex itself.
 */
const STOPS: readonly Stop[] = EVENTS.map(({ name }, n) => {
  const term = n === EVENTS.length - 1 ? 'goal' : 'milestone'
  const info = NAMED[name]!
  return { event: name, mark: termMark(term), name: info.name, place: info.place }
})

/**
 * Reads the arc length drawn on a dial for `share`, leaving a visible notch on
 * a partial share such as 149/150 so it reads apart from a full 100% ring.
 */
export function arcOf(share: number, reached: number, total: number): number {
  if (share <= 0) return 0
  if (reached >= total) return RING.circumference
  return Math.min(RING.notch, share) * RING.circumference
}

/**
 * Writes `share` as a whole percent.
 */
export const percentOf = (share: number): string =>
  `${share > 0 && share < 1 ? Math.min(99, Math.max(1, Math.round(share * 100))) : share * 100}%`

/**
 * Writes how many of `entry`'s last-evaluation episodes set the flag at `step`.
 */
export const episodesOf = (entry: Reached, step: number): string =>
  `${count(entry.counts[step]!)} of ${counted(entry.episodes, 'episode')}`

/**
 * Writes how many of `entry`'s runs set the flag at `step` in at least one
 * episode.
 */
export const runsOf = (entry: Reached, step: number): string =>
  `${entry.seeds.filter((run) => run.counts[step]! > 0).length} of ${counted(entry.seeds.length, 'run')}`

/**
 * Writes a plain one- or two-sentence summary of how the groups in `groups`
 * fared on the flag at `step`.
 */
export function takeawayOf(groups: readonly Reached[], step: number): string {
  const every =
    groups.length === 1
      ? 'the only group'
      : groups.length === 2
        ? 'both groups'
        : `all ${groups.length} groups`
  const hits = groups.filter((entry) => entry.counts[step]! > 0)
  if (hits.length === 0) {
    const episodes = groups[0]!.episodes
    const same = episodes > 0 && groups.every((entry) => entry.episodes === episodes)
    return same
      ? `No run set it at its last evaluation, with ${every} at 0 of ${counted(episodes, 'episode')}.`
      : `No run set it at its last evaluation, with ${every} at 0%.`
  }

  const parts = hits.map((entry) => `${entry.group.name} (${entry.counts[step]!}/${entry.episodes})`)
  const joined =
    parts.length <= 2 ? parts.join(' and ') : `${parts.slice(0, -1).join(', ')}, and ${parts.at(-1)}`
  const rest = groups.length - hits.length
  if (rest === 0) {
    return `${every[0]!.toUpperCase()}${every.slice(1)} set this flag at the last evaluation: ${joined}.`
  }
  const tail = `The remaining ${rest === 1 ? 'group' : rest} set it in no episode.`
  return `${hits.length} of ${groups.length} groups set this flag at the last evaluation: ${joined}. ${tail}`
}

/**
 * Reads the stop index before which the frontier divider stands, or `-1` where
 * either no group reached any flag or a group already reached the last flag.
 */
export function frontierAt(furthest: number, total: number): number {
  return furthest >= 0 && furthest < total - 1 ? furthest + 1 : -1
}

/**
 * Reads the CSS grid columns of the milestone stepper, inserting an `auto`
 * track for the frontier divider when one splits reached and unreached flags.
 */
export function stepColumnsOf(furthest: number, total: number): string {
  const split = frontierAt(furthest, total)
  return split === -1
    ? `repeat(${total}, minmax(0, 1fr))`
    : `repeat(${split}, minmax(0, 1fr)) auto repeat(${total - split}, minmax(0, 1fr))`
}

/**
 * Reads every committed group in `source` across the seven milestone flags,
 * opening on the furthest flag reached and defaulting the focused group to
 * `ppo-curriculum` when present, or `null` where no run is committed.
 */
export function milestonesOf(source: results.Results = results.COMMITTED): Milestones | null {
  const raw = results.groupsOf(source).filter((group) => group.runs.length > 0)
  if (raw.length === 0) return null

  const groups: Reached[] = raw.map((group) => {
    const seeds = group.runs
      .toSorted((left, right) => left.seed - right.seed)
      .map((run) => ({
        counts: STOPS.map((stop) => run.flags[stop.event] ?? 0),
        episodes: run.episodes,
        seed: run.seed
      }))
    const episodes = seeds.reduce((sum, run) => sum + run.episodes, 0)
    const counts = STOPS.map((_, n) => seeds.reduce((sum, run) => sum + run.counts[n]!, 0))
    const shares = counts.map((total) => (episodes === 0 ? 0 : total / episodes))
    const frontier = counts.findLastIndex((total) => total > 0)
    return { counts, episodes, frontier, group, seeds, shares }
  })

  const furthest = Math.max(-1, ...groups.map((entry) => entry.frontier))
  const preferred = groups.find((entry) => entry.group.id === 'ppo-curriculum') ?? groups[0]!
  const initialGroup = preferred.group.id
  const initialStep = Math.max(0, furthest)

  return { furthest, groups, initialGroup, initialStep, stops: STOPS }
}
