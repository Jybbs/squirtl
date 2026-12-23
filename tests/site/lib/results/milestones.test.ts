import { describe, expect, it } from 'vitest'

import { termMark } from '../../../../docs/.vitepress/lib/game/actors.ts'
import * as milestones from '../../../../docs/.vitepress/lib/results/milestones.ts'
import type * as results from '../../../../docs/.vitepress/lib/results/results.ts'
import FIXTURE from './fixtures/results.json' with { type: 'json' }

const RESULTS = FIXTURE as unknown as results.Results

describe('milestonesOf', () => {
  it('aggregates per-flag shares, frontiers, and sorted seeds across every committed group', () => {
    const data = milestones.milestonesOf(RESULTS)!

    expect(data.stops.map((stop) => [stop.name, stop.place])).toStrictEqual([
      ['Oak appeared', 'Pallet Town'],
      ['Followed Oak', 'Oak’s lab'],
      ['Oak asked', 'Oak’s lab'],
      ['Got the starter', 'Oak’s lab'],
      ['Battled the rival', 'Oak’s lab'],
      ['Got Oak’s parcel', 'Viridian City'],
      ['Got the Pokédex', 'Oak’s lab']
    ])
    expect([data.furthest, data.initialStep, data.initialGroup]).toStrictEqual([3, 3, 'ppo-curriculum'])
    expect(
      data.groups.map((entry) => [
        entry.group.id,
        entry.episodes,
        entry.frontier,
        entry.counts[3],
        entry.counts[4]
      ])
    ).toStrictEqual([
      ['dqn-bedroom', 30, -1, 0, 0],
      ['ppo-bedroom', 60, 3, 60, 0],
      ['ppo-curriculum', 60, 3, 59, 0],
      ['pqn-bedroom', 30, -1, 0, 0],
      ['pqn-curriculum', 30, -1, 0, 0]
    ])
    expect(data.groups[2]!.seeds.map((run) => [run.seed, run.counts[3], run.episodes])).toStrictEqual([
      [4, 29, 30],
      [5, 30, 30]
    ])
  })
})

describe('milestonesOf defaults', () => {
  it('returns null when no run is committed', () => {
    expect(milestones.milestonesOf({ comparisons: [], random: null, runs: [] })).toBeNull()
  })

  it('defaults to the committed runs and falls back to the first group when ppo-curriculum is absent', () => {
    const committed = milestones.milestonesOf()
    const dqnOnly = milestones.milestonesOf({
      comparisons: RESULTS.comparisons.slice(0, 1),
      random: RESULTS.random,
      runs: [{ ...RESULTS.runs[0]!, episodes: 0, flags: {} }]
    })!

    expect(committed?.stops).toHaveLength(7)
    expect([dqnOnly.furthest, dqnOnly.initialStep, dqnOnly.initialGroup]).toStrictEqual([
      -1,
      0,
      'dqn-bedroom'
    ])
    expect(dqnOnly.groups[0]!.shares).toStrictEqual([0, 0, 0, 0, 0, 0, 0])
  })
})

describe('arcOf', () => {
  it('draws no arc at zero, a notched arc below 100%, and a closed circle at 100%', () => {
    const { circumference, notch } = milestones.RING

    expect(milestones.arcOf(0, 0, 150)).toBe(0)
    expect(milestones.arcOf(1, 150, 150)).toBe(circumference)
    expect(milestones.arcOf(149 / 150, 149, 150)).toBeCloseTo(notch * circumference, 6)
    expect(milestones.arcOf(0.5, 75, 150)).toBeCloseTo(0.5 * circumference, 6)
  })
})

describe('frontier layout', () => {
  it('places the frontier divider only when some flags are reached and others lie ahead', () => {
    expect([
      milestones.frontierAt(-1, 7),
      milestones.frontierAt(3, 7),
      milestones.frontierAt(6, 7)
    ]).toStrictEqual([-1, 4, -1])

    expect([
      milestones.stepColumnsOf(-1, 7),
      milestones.stepColumnsOf(3, 7),
      milestones.stepColumnsOf(6, 7)
    ]).toStrictEqual([
      'repeat(7, minmax(0, 1fr))',
      'repeat(4, minmax(0, 1fr)) auto repeat(3, minmax(0, 1fr))',
      'repeat(7, minmax(0, 1fr))'
    ])
  })
})

describe('milestones formatting', () => {
  it(
    'writes percentages, episode counts, run counts, and plain takeaways across zero, partial, and all ' +
      'groups',
    () => {
      const data = milestones.milestonesOf(RESULTS)!
      const ppoCur = data.groups[2]!
      const equal = data.groups.filter((entry) => entry.episodes === 60)
      const three = [...equal, { ...data.groups[0]!, counts: [30, 30, 30, 30, 0, 0, 0] }]

      expect(milestones.percentOf(149 / 150)).toBe('99%')
      expect(milestones.episodesOf(ppoCur, 3)).toBe('59 of 60 episodes')
      expect(milestones.runsOf(ppoCur, 3)).toBe('2 of 2 runs')

      const partial = milestones.takeawayOf(data.groups, 3)
      const oneLeft = milestones.takeawayOf(data.groups.slice(0, 2), 3)
      const zeroMix = milestones.takeawayOf(data.groups, 4)
      const zeroEq = milestones.takeawayOf(equal, 4)
      const allHit = milestones.takeawayOf(three, 3)

      expect(partial).toBe(
        '2 of 5 groups set this flag at the last evaluation: PPO (60/60) and PPO, curriculum (59/60). ' +
          'The remaining 3 set it in no episode.'
      )
      expect(oneLeft).toBe(
        '1 of 2 groups set this flag at the last evaluation: PPO (60/60). ' +
          'The remaining group set it in no episode.'
      )
      expect(zeroMix).toBe('No run set it at its last evaluation, with all 5 groups at 0%.')
      expect(zeroEq).toBe('No run set it at its last evaluation, with all 2 groups at 0 of 60 episodes.')
      expect(allHit).toBe(
        'All 3 groups set this flag at the last evaluation: ' +
          'PPO (60/60), PPO, curriculum (59/60), and Deep Q-network (30/30).'
      )

      for (const line of [partial, oneLeft, zeroMix, zeroEq, allHit]) expect(line).toBePublishedProse()
    }
  )
})

describe('milestonesOf marks and empty groups', () => {
  it('marks the Pokédex with the goal apart from the milestones before it', () => {
    const { stops } = milestones.milestonesOf(RESULTS)!

    expect(stops.map((stop) => stop.mark)).toStrictEqual([
      ...Array.from({ length: stops.length - 1 }, () => termMark('milestone')),
      termMark('goal')
    ])
  })

  it('leaves out a group holding no run', () => {
    const runs = RESULTS.runs.filter((run) => run.agent !== 'dqn')

    expect(
      milestones.milestonesOf({ ...RESULTS, runs })!.groups.map((entry) => entry.group.id)
    ).toStrictEqual(['ppo-bedroom', 'ppo-curriculum', 'pqn-bedroom', 'pqn-curriculum'])
    expect(milestones.milestonesOf({ ...RESULTS, runs: [] })).toBeNull()
  })

  it('counts no run whose episodes never set the flag', () => {
    const { groups } = milestones.milestonesOf(RESULTS)!

    expect(milestones.runsOf(groups[2]!, 4)).toBe('0 of 2 runs')
  })
})
