import { describe, expect, it } from 'vitest'

import * as results from '../../../../docs/.vitepress/lib/results/results.ts'
import * as sticky from '../../../../docs/.vitepress/lib/results/sticky.ts'
import FIXTURE from './fixtures/results.json' with { type: 'json' }

/**
 * Seven runs across every agent and both starts, none carrying sticky plays.
 */
const RESULTS = FIXTURE as unknown as results.Results

/**
 * Builds a copy of `run` whose last score carries `play`.
 */
function replaceLast(run: results.Results['runs'][number], play: results.Sticky | null) {
  const scores = [...run.scores]
  const last = scores.at(-1)!
  scores[scores.length - 1] = {
    argmax: last.argmax,
    reached: last.reached,
    reward: last.reward,
    step: last.step,
    sticky: play
  }
  return {
    agent: run.agent,
    baseline: run.baseline,
    curriculum: run.curriculum,
    name: run.name,
    scores: scores,
    seed: run.seed
  }
}

/**
 * Copies `RESULTS` replacing the last score's `sticky` play on each run whose
 * name `byName` maps.
 */
function withSticky(byName: Readonly<Record<string, results.Sticky | null>>): results.Results {
  return {
    comparisons: RESULTS.comparisons,
    random: RESULTS.random,
    runs: RESULTS.runs.map((run) => (run.name in byName ? replaceLast(run, byName[run.name]!) : run))
  }
}

/**
 * Builds sticky plays for every run in `RESULTS`, with PPO curriculum beating
 * PPO bedroom on steps at the same 80% share, PQN at 50%, and DQN at 0%.
 */
function allRecorded(): results.Results {
  const byName: Record<string, results.Sticky> = {}
  for (const run of RESULTS.runs) {
    if (run.agent === 'dqn') {
      byName[run.name] = { reached: 0, steps: null }
    } else if (run.agent === 'pqn') {
      byName[run.name] = { reached: 0.5, steps: 600 }
    } else if (run.curriculum) {
      byName[run.name] = { reached: 0.8, steps: run.seed === 4 ? 410 : 430 }
    } else {
      byName[run.name] = { reached: 0.8, steps: run.seed === 2 ? 500 : 520 }
    }
  }
  return withSticky(byName)
}

/**
 * Builds a single-run `Results` whose sticky play reached no goal.
 */
function noneReached(): results.Results {
  return {
    comparisons: [RESULTS.comparisons[0]!],
    random: RESULTS.random,
    runs: [replaceLast(RESULTS.runs[0]!, { reached: 0, steps: null })]
  }
}

/**
 * Builds five DQN runs of which one seed reaches the goal under sticky actions,
 * a share the interquartile mean trims.
 */
function oneSeedReaching(): results.Results {
  return {
    comparisons: [RESULTS.comparisons[0]!],
    random: RESULTS.random,
    runs: [1, 2, 3, 4, 5].map((seed) => {
      const play = seed === 1 ? { reached: 0.2, steps: 812 } : { reached: 0, steps: null }
      return Object.assign(replaceLast(RESULTS.runs[0]!, play), { name: `dqn-bedroom-${seed}`, seed: seed })
    })
  }
}

/**
 * Finds the first PPO bedroom run's name in `RESULTS`.
 */
const FIRST_PPO_BEDROOM = RESULTS.runs.find((run) => run.agent === 'ppo' && !run.curriculum)!.name

describe('stickyOf', () => {
  it('returns null where no run is committed', () => {
    expect(sticky.stickyOf({ comparisons: [], random: null, runs: [] })).toBeNull()
  })

  it('reads runs recorded before sticky actions as lacking that play across every agent', () => {
    const laid = sticky.stickyOf(RESULTS)!

    expect([
      laid.recorded,
      laid.runs,
      laid.lanes.map((lane) => [lane.group.id, lane.reached, lane.steps])
    ]).toStrictEqual([
      0,
      7,
      [
        ['dqn-bedroom', null, null],
        ['ppo-bedroom', null, null],
        ['ppo-curriculum', null, null],
        ['pqn-bedroom', null, null],
        ['pqn-curriculum', null, null]
      ]
    ])
    expect(laid.takeaway.head).toBe('No committed run records the sticky-action play yet.')
    expect(laid.takeaway.says).toBe(
      'Runs recorded before sticky actions were added lack this play, so each agent stands ' +
        'unrecorded until an evaluation holding it is committed.'
    )
  })

  it('aggregates sticky share and steps per group across every agent', () => {
    const laid = sticky.stickyOf(allRecorded())!

    expect(laid.lanes.map((lane) => [lane.group.id, lane.reached, lane.steps])).toStrictEqual([
      ['dqn-bedroom', 0, null],
      ['ppo-bedroom', 0.8, 510],
      ['ppo-curriculum', 0.8, 420],
      ['pqn-bedroom', 0.5, 600],
      ['pqn-curriculum', 0.5, 600]
    ])
  })

  it('lays out every committed run under docs/runs/ without failing', () => {
    const laid = sticky.stickyOf()!

    expect(laid.lanes.length).toBeGreaterThan(0)
    expect(laid.runs).toBe(results.COMMITTED.runs.length)
  })
})

describe('stickyOf’s takeaway', () => {
  it('picks the leading agent by share and breaks ties by fewer steps', () => {
    expect(sticky.stickyOf(allRecorded())!.takeaway).toStrictEqual({
      head: 'PPO, curriculum reaches the goal in 80% of sticky-action episodes in 420 steps.',
      says:
        'Across all 7 committed runs, each agent’s interquartile mean at its runs’ last evaluations under ' +
        'repeat probability 0.25.'
    })
  })

  it('handles partial coverage where only some runs carry sticky plays', () => {
    const laid = sticky.stickyOf(withSticky({ [FIRST_PPO_BEDROOM]: { reached: 0.6, steps: 350.4 } }))!
    const lane = laid.lanes.find((each) => each.group.id === 'ppo-bedroom')!

    expect([laid.recorded, laid.runs, lane.recorded, lane.reached, lane.steps]).toStrictEqual([
      1, 7, 1, 0.6, 350.4
    ])
    expect(laid.takeaway.says).toBe(
      'Across 1 of 7 committed runs, each agent’s interquartile mean at its runs’ last evaluations under ' +
        'repeat probability 0.25, since earlier runs lack this play.'
    )
  })

  it('reads one committed run as one run where its sticky play reaches no goal', () => {
    expect(sticky.stickyOf(noneReached())!.takeaway).toStrictEqual({
      head: 'Every recorded agent’s interquartile mean share reaching the goal under sticky actions is 0%.',
      says: 'In the only committed run, at its last evaluation under repeat probability 0.25.'
    })
  })

  it('claims only a 0% interquartile mean where one seed of a lane reaches the goal', () => {
    const laid = sticky.stickyOf(oneSeedReaching())!

    expect(laid.lanes.map((lane) => [lane.reached, lane.seeds.map((seed) => seed.reached)])).toStrictEqual([
      [0, [0.2, 0, 0, 0, 0]]
    ])
    expect(laid.takeaway).toStrictEqual({
      head: 'Every recorded agent’s interquartile mean share reaching the goal under sticky actions is 0%.',
      says:
        'Across all 5 committed runs, each agent’s interquartile mean at its runs’ last evaluations under ' +
        'repeat probability 0.25.'
    })
  })
})

describe('shareText, stepsText, and laneSummary', () => {
  it('formats shares, steps, and unrecorded runs', () => {
    const lane = sticky.stickyOf(RESULTS)!.lanes[0]!

    expect([
      sticky.shareText(null),
      sticky.shareText(0.8333),
      sticky.stepsText(null, false),
      sticky.stepsText(null, true),
      sticky.stepsText(1234.6, true),
      sticky.laneSummary(lane),
      sticky.laneSummary({ ...lane, reached: 0, recorded: 1, steps: null }),
      sticky.laneSummary({ ...lane, reached: 0.75, recorded: 1, steps: 412.2 })
    ]).toStrictEqual([
      'Not recorded',
      '83%',
      '',
      'No goal',
      '1,235 steps',
      'Not recorded',
      '0%, no goal reached',
      '75%, 412 steps'
    ])
  })

  it('names the steps of a 0% interquartile mean lane as those where the goal was reached', () => {
    const lane = sticky.stickyOf(oneSeedReaching())!.lanes[0]!

    expect(sticky.laneSummary(lane)).toBe('0% interquartile mean, 812 steps where reached')
  })
})
