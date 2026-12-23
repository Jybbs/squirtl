// @vitest-environment happy-dom
import { enableAutoUnmount, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'

import type { Results } from '../../../../../docs/.vitepress/lib/results/results.ts'
import { held } from '../../../common/results.ts'
import FIXTURE from '../../../lib/results/fixtures/results.json' with { type: 'json' }

const { ResultsSticky } = await import('../../../../../docs/.vitepress/theme/components/results/sticky.tsx')

enableAutoUnmount(afterEach)

/**
 * Builds a copy of the fixture where every run carries sticky outcomes at its
 * last evaluation, DQN reaching no goal and PQN/PPO reaching 80% in 420 steps.
 */
function recordedFixture(): Results {
  const base = FIXTURE as unknown as Results
  const runs = []
  for (const run of base.runs) {
    const play = run.agent === 'dqn' ? { reached: 0, steps: null } : { reached: 0.8, steps: 420 }
    const scores = [...run.scores]
    const last = scores.at(-1)!
    scores[scores.length - 1] = {
      argmax: last.argmax,
      reached: last.reached,
      reward: last.reward,
      step: last.step,
      sticky: play
    }
    runs.push({
      agent: run.agent,
      baseline: run.baseline,
      curriculum: run.curriculum,
      name: run.name,
      scores: scores,
      seed: run.seed
    })
  }
  return { comparisons: base.comparisons, random: base.random, runs }
}

describe('ResultsSticky', () => {
  it('draws nothing until a run is committed', () => {
    held.runs = false
    expect(mount(ResultsSticky).html()).toBe('')
  })

  it('draws every committed group and marks pre-change runs as not recorded', () => {
    held.runs = true
    const wrapper = mount(ResultsSticky)
    const seeds = wrapper.findAll('.results-sticky-seed')

    expect(wrapper.find('p').text()).toBe('No committed run records the sticky-action play yet.')
    expect(wrapper.findAll('section')).toHaveLength(5)
    expect(seeds).toHaveLength(7)
    expect(seeds.every((tile) => tile.attributes('data-recorded') === undefined)).toBe(true)
    expect(seeds[0]!.text()).toContain('Not recorded')
  })

  it('draws each recorded seed’s sticky share and steps to the goal', () => {
    const wrapper = mount(ResultsSticky, { props: { results: recordedFixture() } })
    const seeds = wrapper.findAll('.results-sticky-seed')

    expect(wrapper.find('p').text()).toContain('80% of sticky-action episodes in 420 steps.')
    expect(seeds.every((tile) => tile.attributes('data-recorded') === '')).toBe(true)
    expect(seeds[0]!.text()).toContain('0%')
    expect(seeds[0]!.text()).toContain('No goal')
    expect(seeds[1]!.text()).toContain('80%')
    expect(seeds[1]!.text()).toContain('420 steps')
  })

  it('draws each lane’s tiles in seed order whatever order the runs arrive in', () => {
    const recorded = recordedFixture()
    const reversed = { ...recorded, runs: recorded.runs.toReversed() }
    const wrapper = mount(ResultsSticky, { props: { results: reversed } })
    const labels = wrapper.findAll('.results-sticky-seed > span:first-child').map((label) => label.text())

    expect(labels).toStrictEqual(['Seed 1', 'Seed 2', 'Seed 3', 'Seed 4', 'Seed 5', 'Seed 6', 'Seed 7'])
  })
})
