import { count } from '../widgets/numbers.ts'
import * as results from './results.ts'

/**
 * One seed's sticky-action play at its last evaluation: its seed, whether the
 * run recorded sticky actions, and the share reaching the goal beside the mean
 * steps the episodes reaching it took (`null` where none reached it or the run
 * predates sticky actions).
 */
export interface StickySeed {
  reached: number | null
  recorded: boolean
  seed: number
  steps: number | null
}

/**
 * One agent-and-start group's sticky-action plays at each run's last
 * evaluation: the group, the interquartile mean share reaching the goal and
 * steps to it across its recorded runs (`null` where none recorded it or none
 * reached the goal), how many of its runs recorded the play, and each seed in
 * seed order.
 */
export interface StickyLane {
  group: results.Group
  reached: number | null
  recorded: number
  seeds: readonly StickySeed[]
  steps: number | null
}

/**
 * What the sticky-action plays across every agent show, as the heading over
 * the widget and the sentence beneath it.
 */
interface Takeaway {
  head: string
  says: string
}

/**
 * Every committed group's sticky-action results at its last evaluation, beside
 * how many runs carry the play, the total runs, and the takeaway.
 */
export interface StickySummary {
  lanes: readonly StickyLane[]
  recorded: number
  runs: number
  takeaway: Takeaway
}

/**
 * Spells `reached` as a whole percent, or `Not recorded` where the run
 * predates sticky actions.
 */
export function shareText(reached: number | null): string {
  return reached === null ? 'Not recorded' : `${Math.round(reached * 100)}%`
}

/**
 * Spells `steps` rounded to whole steps, `No goal` where a recorded sticky
 * play reached the goal in no episode, and an empty string where the run
 * predates sticky actions.
 */
export function stepsText(steps: number | null, recorded: boolean): string {
  if (!recorded) return ''
  return steps === null ? 'No goal' : `${count(Math.round(steps))} steps`
}

/**
 * Summarizes `lane`'s interquartile mean share reaching the goal and steps to
 * it across its runs that recorded sticky actions, or notes that none did.
 */
export function laneSummary(lane: StickyLane): string {
  if (lane.reached === null) return 'Not recorded'
  const share = `${Math.round(lane.reached * 100)}%`
  if (lane.steps === null) return `${share}, no goal reached`
  const steps = `${count(Math.round(lane.steps))} steps`
  return lane.reached === 0 ? `${share} interquartile mean, ${steps} where reached` : `${share}, ${steps}`
}

/**
 * Picks the lane with the highest interquartile mean share reaching the goal
 * among `recorded`, breaking ties by the fewest steps to the goal and then the
 * lane order.
 */
function leaderOf(lanes: readonly StickyLane[]): StickyLane {
  return lanes.reduce((best, lane) => {
    if (lane.reached! > best.reached!) return lane
    if (lane.reached! < best.reached!) return best
    if (lane.steps !== null && (best.steps === null || lane.steps < best.steps)) return lane
    return best
  })
}

/**
 * Reads what the sticky-action plays across `lanes` show at each run's last
 * evaluation.
 */
function takeawayOf(lanes: readonly StickyLane[], recorded: number, runs: number): Takeaway {
  if (recorded === 0)
    return {
      head: 'No committed run records the sticky-action play yet.',
      says:
        'Runs recorded before sticky actions were added lack this play, so each agent stands ' +
        'unrecorded until an evaluation holding it is committed.'
    }

  const withData = lanes.filter((lane) => lane.reached !== null)
  const best = leaderOf(withData)
  const coverage = recorded === runs ? `all ${count(runs)}` : `${count(recorded)} of ${count(runs)}`
  const scope =
    runs === 1
      ? 'In the only committed run, at its last evaluation'
      : `Across ${coverage} committed runs, each agent’s interquartile mean at its runs’ last evaluations`
  const tail = recorded < runs ? ', since earlier runs lack this play' : ''
  const says = `${scope} under repeat probability 0.25${tail}.`

  if (best.reached === 0)
    return {
      head: 'Every recorded agent’s interquartile mean share reaching the goal under sticky actions is 0%.',
      says: says
    }

  const steps = best.steps === null ? '' : ` in ${count(Math.round(best.steps))} steps`
  return {
    head:
      `${best.group.name} reaches the goal in ${Math.round(best.reached! * 100)}% of ` +
      `sticky-action episodes${steps}.`,
    says: says
  }
}

/**
 * Lays out every committed agent's sticky-action plays in `source` at each
 * run's last evaluation, in seed order within each agent-and-start group, or
 * `null` where no run is committed.
 */
export function stickyOf(source: results.Results = results.COMMITTED): StickySummary | null {
  const groups = results.groupsOf(source).filter((group) => group.runs.length > 0)
  if (groups.length === 0) return null

  const lanes: StickyLane[] = groups.map((group) => {
    const seeds = group.runs
      .toSorted((one, other) => one.seed - other.seed)
      .map((run) => {
        const last = run.scores.at(-1)?.sticky ?? null
        return {
          reached: last?.reached ?? null,
          recorded: last !== null,
          seed: run.seed,
          steps: last?.steps ?? null
        }
      })
    const recorded = seeds.filter((seed) => seed.recorded)
    const withSteps = recorded.flatMap((seed) => (seed.steps === null ? [] : [seed.steps]))
    return {
      group: group,
      reached: recorded.length > 0 ? results.interquartile(recorded.map((seed) => seed.reached!)) : null,
      recorded: recorded.length,
      seeds: seeds,
      steps: withSteps.length > 0 ? results.interquartile(withSteps) : null
    }
  })
  const recorded = lanes.reduce((sum, lane) => sum + lane.recorded, 0)
  const runs = lanes.reduce((sum, lane) => sum + lane.seeds.length, 0)

  return {
    lanes: lanes,
    recorded: recorded,
    runs: runs,
    takeaway: takeawayOf(lanes, recorded, runs)
  }
}
