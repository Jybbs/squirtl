import { describe, expect, it } from 'vitest'

import { LANES, finalsWidth } from '../../../../docs/.vitepress/lib/results/lanes.ts'
import { lanesOf } from '../../../../docs/.vitepress/lib/results/layout.ts'
import * as results from '../../../../docs/.vitepress/lib/results/results.ts'
import { labelWidth } from '../../../../docs/.vitepress/lib/results/steps.ts'
import FIXTURE from './fixtures/results.json' with { type: 'json' }

/**
 * The groups of the seven runs the fixture holds.
 */
const GROUPS = results.groupsOf(FIXTURE as unknown as results.Results)

/**
 * Lays the figure out `width` pixels wide with the side `side` widened.
 */
const at = (width: number, side: 'curves' | 'finals' | null) =>
  lanesOf(GROUPS, width, finalsWidth(width, side, labelWidth(GROUPS, width)))

/**
 * Reads the text of each label along an axis, its titles last.
 */
const axis = (drawn: { labels: readonly { text: string }[]; titles: readonly { text: string }[] }) =>
  [...drawn.labels, ...drawn.titles].map((label) => label.text)

/**
 * Reads where the first verdict of a stacked figure `width` pixels wide starts.
 */
const facts = (width: number) => lanesOf(GROUPS, width, 0).lanes[0]!.odds[0]!.label.x

describe('lanesOf', () => {
  it(
    'lays out a lane a group, its heads naming the agent, the start, and the share, at rest neither side ' +
      'folded',
    () => {
      const drawn = at(688, null)

      expect(drawn.lanes.map((lane) => lane.heads.map((head) => head.text))).toStrictEqual([
        ['DQN · BEDROOM', '0%'],
        ['PPO · BEDROOM', '100% [90, 100]'],
        ['PPO · CURRICULUM', '100% [100, 100]'],
        ['PQN · BEDROOM', '40%'],
        ['PQN · CURRICULUM', '80%']
      ])
      expect([drawn.opened, drawn.folded, drawn.sides]).toStrictEqual([
        0,
        { curves: 0, finals: 0 },
        { curves: [150, 432], finals: [432, 688] }
      ])
    }
  )

  it('reads each lane’s verdicts against random presses and, along the curriculum, against the bedroom', () => {
    expect(
      at(688, 'finals').lanes.map((lane) => lane.odds.map((line) => `${line.label.text} ${line.word.text}`))
    ).toStrictEqual([
      ['VS RANDOM BELOW'],
      ['VS RANDOM BEATS'],
      ['VS RANDOM BEATS', 'VS BEDROOM NOT CLEAR'],
      ['VS RANDOM NOT CLEAR'],
      ['VS RANDOM NOT CLEAR', 'VS BEDROOM WORSE']
    ])
  })
})

describe('lanesOf’s fold', () => {
  it('opens the verdicts and folds the curves to their tab once the last evaluation widens', () => {
    const drawn = at(688, 'finals')

    expect([drawn.opened, drawn.folded]).toStrictEqual([1, { curves: 1, finals: 0 }])
  })

  it(
    'folds the last evaluation to a tab reading its verdict against random presses once the curves ' +
      'widen',
    () => {
      const drawn = at(688, 'curves')

      expect([drawn.opened, drawn.folded, drawn.lanes.map((lane) => lane.tab.word.text)]).toStrictEqual([
        0,
        { curves: 0, finals: 1 },
        ['BELOW', 'BEATS', 'BEATS', 'NOT CLEAR', 'NOT CLEAR']
      ])
    }
  )
})

/**
 * The fixture groups with the first lane shortened to two runs stopping near
 * 0.75M of a 2.5M plan.
 */
const WITH_SHORT = (() => {
  const dqn = GROUPS[0]!
  const first = dqn.runs[0]!
  const scores = first.scores.slice(0, 1)
  return [
    {
      ...dqn,
      runs: [
        { ...first, planned: 2_500_000, scores, step: 752_566 },
        { ...first, planned: 2_500_000, scores, seed: 8, step: 759_968 }
      ]
    },
    ...GROUPS.slice(1)
  ]
})()

/**
 * The short fixture groups with the first lane's runs planning different step
 * counts, the second stopping 5,000 steps short of its plan.
 */
const WITH_TWO_PLANS = (() => {
  const [short, ...rest] = WITH_SHORT
  const [first, second] = short!.runs
  return [
    {
      ...short!,
      runs: [
        { ...first!, planned: 2_000_000 },
        { ...second!, step: 2_495_000 }
      ]
    },
    ...rest
  ]
})()

describe('lanesOf’s short runs', () => {
  it(
    'names each lane’s last evaluation steps, outlines unrun spans, and places a plan tick only on ' +
      'short lanes',
    () => {
      const drawn = lanesOf(WITH_SHORT, 688, finalsWidth(688, null, labelWidth(WITH_SHORT, 688)))

      expect(drawn.lanes.map((lane) => [lane.steps.value, lane.steps.of])).toStrictEqual([
        ['0.75–0.76M', '2.5M'],
        ['1.5M', null],
        ['1.5M', null],
        ['1.5M', null],
        ['1.5M', null]
      ])
      expect(drawn.lanes[0]!.steps).toStrictEqual({ of: '2.5M', value: '0.75–0.76M', x: 18, y: 42 })
      expect(drawn.lanes[0]!.rows.map((row) => row.unrun!.width > 0)).toStrictEqual([true, true])
      expect(drawn.lanes[0]!.plans).toStrictEqual([
        {
          bottom: drawn.lanes[0]!.rows.at(-1)!.y + LANES.row + 4,
          top: drawn.lanes[0]!.rows[0]!.y - 4,
          x: 437
        }
      ])
      expect(drawn.lanes.slice(1).flatMap((lane) => lane.rows.map((row) => row.unrun))).toStrictEqual([
        null,
        null,
        null,
        null,
        null,
        null
      ])
      expect(drawn.lanes.slice(1).map((lane) => lane.plans)).toStrictEqual([[], [], [], []])
      expect(axis(drawn.steps)).toContain('2.5')
    }
  )

  it('places a plan tick at each planned step a lane’s short runs fell short of', () => {
    expect(lanesOf(WITH_TWO_PLANS, 390, 0).lanes[0]!.plans.map((plan) => plan.x)).toStrictEqual([312, 390])
  })

  it('ends the 2px outline of a run short by less than its 1.5px inset at its plan tick', () => {
    expect(lanesOf(WITH_TWO_PLANS, 390, 0).lanes[0]!.rows[1]!.unrun).toStrictEqual({ width: 2, x: 388 })
  })
})

/**
 * The fixture groups with the first lane's one run evaluating a step past its
 * plan.
 */
const PAST_PLAN = (() => {
  const [dqn, ...rest] = GROUPS
  const run = dqn!.runs[0]!
  return [{ ...dqn!, runs: [{ ...run, planned: run.step - 1 }] }, ...rest]
})()

describe('lanesOf’s unrun outlines', () => {
  it('outlines each short run from 1.5px past its last evaluation to its plan tick', () => {
    expect(lanesOf(WITH_SHORT, 390, 0).lanes[0]!.rows.map((row) => row.unrun)).toStrictEqual([
      { width: 271.1, x: 118.9 },
      { width: 269.9, x: 120.1 }
    ])
  })

  it('outlines no run that evaluated past its plan', () => {
    const lane = lanesOf(PAST_PLAN, 390, 0).lanes[0]!

    expect([lane.rows.map((row) => row.unrun), lane.plans]).toStrictEqual([[null], []])
  })
})

describe('lanesOf’s step placement', () => {
  it('sets each lane’s steps beside its name from 1000px and widens the label gutter to fit', () => {
    const label = labelWidth(WITH_SHORT, 1280)
    const drawn = lanesOf(WITH_SHORT, 1280, finalsWidth(1280, null, label))
    const lane = drawn.lanes[0]!

    expect(label).toBeGreaterThan(LANES.label)
    expect(drawn.sides!.curves[0]).toBe(label)
    expect([lane.steps.x > lane.heads[0]!.x, lane.steps.y]).toStrictEqual([true, lane.heads[0]!.y])
  })

  it(
    'sets each lane’s steps on its own line under the name and keeps the plan tick on the curves when ' +
      'stacked',
    () => {
      const drawn = lanesOf(WITH_SHORT, 390, 0)
      const lane = drawn.lanes[0]!

      expect([lane.steps.x, lane.steps.y]).toStrictEqual([18, lane.heads[0]!.y + LANES.stepHead])
      expect(lane.plans).toStrictEqual([
        { bottom: lane.rows.at(-1)!.y + LANES.row + 4, top: lane.rows[0]!.y - 4, x: 390 }
      ])
    }
  )
})

describe('lanesOf’s lanes', () => {
  it('shades each seed’s cells by its share at each evaluation, hatching only the curriculum’s rows', () => {
    const drawn = at(688, null)

    expect(
      drawn.lanes.map((lane) =>
        lane.rows.map((row) => [row.cells.map((cell) => cell.shade), row.hatch !== null])
      )
    ).toStrictEqual([
      [[[0, 0, 0], false]],
      [
        [[2, 3, 3], false],
        [[1, 3, 3], false]
      ],
      [
        [[3, 3, 3], true],
        [[3, 3, 3], true]
      ],
      [[[0, 1, 2], false]],
      [[[1, 2, 3], true]]
    ])
  })

  it('rises each seed from its random share to its last along the last evaluation’s track', () => {
    const drawn = at(688, 'finals')
    const [x0] = drawn.sides!.finals

    expect(
      drawn.lanes[1]!.bells.map((bell) => [bell.from > x0, bell.from < bell.to, bell.to < 688])
    ).toStrictEqual([
      [true, true, true],
      [true, true, true]
    ])
  })
})

describe('lanesOf’s axes', () => {
  it('titles both axes with the variable and its unit', () => {
    const drawn = at(688, null)

    expect([axis(drawn.steps), axis(drawn.shares)]).toStrictEqual([
      ['0', '0.5', '1', '1.5', 'Environment steps (millions)'],
      ['0%', '25%', '50%', '75%', '100%', 'Last evaluation (% reaching it)']
    ])
  })

  it('stacks the curves above the last evaluation below its widest width, with nothing to fold', () => {
    const drawn = lanesOf(GROUPS, 390, 0)

    expect([
      drawn.sides,
      drawn.opened,
      drawn.folded,
      drawn.lanes.map((lane) => lane.glyphs.length)
    ]).toStrictEqual([null, 1, { curves: 0, finals: 0 }, [2, 2, 2, 2, 2]])
  })

  it(
    'sets the verdicts beside the last evaluation where a stacked figure has the room, and above it where ' +
      'it has not',
    () => {
      expect([facts(500) > 250, facts(390)]).toStrictEqual([true, 20])
    }
  )

  it('thins the labels and breaks each title onto two lines at its narrowest', () => {
    const drawn = lanesOf(GROUPS, 220, 0)

    expect([axis(drawn.steps), axis(drawn.shares)]).toStrictEqual([
      ['0', '1.5', 'Environment steps', '(millions)'],
      ['0%', '50%', '100%', 'Last evaluation', '(% reaching it)']
    ])
  })
})
