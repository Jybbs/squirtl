import { clamp } from '@vueuse/core'

import { type PlotLabel, multiplesOf, round }                         from '../drawing/plot.ts'
import { LANES, WORDS, finalsWidth, laneHeight, oddsLine, oddsOf }    from './lanes.ts'
import type { Axis, Lane, Lanes, OddsLine }                           from './lanes.ts'
import { type Estimate, type Group, percent, verdictOf }              from './results.ts'
import { capsOf, codeWidth, labelWidth, planOf, rowsOf, stepPartsOf } from './steps.ts'

/**
 * Clamps `t` between 0 and 1.
 */
const clamped = (t: number) => clamp(t, 0, 1)

/**
 * Lays out the figure of `groups` at `width` pixels with its last evaluation
 * `finals` wide, side by side from 560px and stacked under it.
 */
export function lanesOf(groups: readonly Group[], width: number, finals: number): Lanes {
  return width < LANES.wide ? stackedOf(groups, width) : wideOf(groups, width, finals)
}

/**
 * The largest step across `groups`, reading each run's planned steps beside
 * its evaluations so a run stopped short still leaves its unrun span on the
 * steps' axis.
 */
function lastOf(groups: readonly Group[]): number {
  return Math.max(...groups.flatMap(group =>
    group.runs.flatMap(run => [run.planned, run.step, ...run.scores.map(score => score.step)])))
}

/**
 * Places a wide lane's step line on the name's row where `beside` holds, and
 * on a third line under its figure otherwise.
 */
function wideSteps(group: Group, lane: number, beside: boolean) {
  const parts = stepPartsOf(group)
  return beside
    ? { ...parts, x: round(18 + codeWidth(capsOf(group)) + 10), y: lane + 12 }
    : { ...parts, x: 18, y: lane + 42 }
}

/**
 * Lays out the figure side by side at `width` pixels: the names in a column at
 * the left, the learning curves, and the last evaluation `finals` wide at the
 * right, whose verdicts open as it widens from its share at rest and which
 * folds either side to its tab under 160px.
 */
function wideOf(groups: readonly Group[], width: number, finals: number): Lanes {
  const tall   = laneHeight(groups)
  const pitch  = tall + LANES.laneGap
  const bottom = groups.length * pitch - LANES.laneGap
  const beside = width >= LANES.beside
  const x0     = labelWidth(groups, width)
  const f0     = round(width - finals)
  const x1     = f0 - LANES.gap
  const rest   = finalsWidth(width, null, x0)
  const opened = clamped((finals - rest) / Math.max(1, finalsWidth(width, 'finals', x0) - rest))
  const s0     = f0 + 2
  const s1     = round(width - 6 - (LANES.facts + LANES.factsAt) * opened)
  const last   = lastOf(groups)
  const lanes  = groups.map((group, n) => {
    const lane = n * pitch
    const at   = {
      factsX : s1 + 6 + LANES.factsAt,
      factsY : lane,
      height : tall,
      lane   : lane,
      last   : last,
      s0     : s0,
      s1     : s1,
      tabX   : (f0 + width) / 2,
      x0     : x0,
      x1     : x1
    }
    return {
      ...laneOf(group, at),
      glyphs : [[6, lane + 8] as const],
      heads  : headsOf(group, 18, lane + 12, null),
      steps  : wideSteps(group, lane, beside)
    }
  })

  return {
    folded : {
      curves : clamped((LANES.fold - (x1 - x0)) / LANES.folding),
      finals : clamped((LANES.fold - finals) / LANES.folding)
    },
    height : bottom + LANES.foot,
    lanes  : lanes,
    opened : opened,
    shares : sharesAxis(s0, s1, bottom + 2, lanes.map(lane => lane.finals.span)),
    sides  : { curves: [x0, round(x1 + LANES.gap / 2)], finals: [round(x1 + LANES.gap / 2), width] },
    steps  : stepsAxis(x0, x1, 0, bottom, last)
  }
}

/**
 * Lays out the figure stacked at `width` pixels: the learning curves across
 * the width with each name and step line over its lane, then the last
 * evaluation beneath with its verdicts beside each lane, or over it where they
 * would leave its scale under 200px.
 */
function stackedOf(groups: readonly Group[], width: number): Lanes {
  const tall   = laneHeight(groups)
  const head   = LANES.head + LANES.stepHead
  const pitch  = head + tall + LANES.laneGap
  const b1     = groups.length * pitch - LANES.laneGap
  const last   = lastOf(groups)
  const steps  = stepsAxis(0, width, 0, b1, last)
  const over   = width - LANES.facts - LANES.factsAt < 200
  const drop   = over ? LANES.drop : 0
  const t2     = b1 + 34 + steps.titles.length * 16 + 22
  const pitch2 = tall + LANES.laneGap + drop
  const s0     = 20
  const s1     = over ? width - 6 : width - LANES.facts - LANES.factsAt
  const b2     = t2 + groups.length * pitch2 - LANES.laneGap
  const lanes  = groups.map((group, n) => {
    const top    = n * pitch
    const lane   = t2 + n * pitch2 + drop
    const shared = { height: tall, last, s0, s1, tabX: 0, x0: 0, x1: width }
    const curve  = laneOf(group, { ...shared, factsX: 0, factsY: 0, lane: top + head })
    const facts  = { factsX: over ? s0 : s1 + LANES.factsAt, factsY: lane - drop }
    const final  = laneOf(group, { ...shared, ...facts, lane })
    return {
      ...final,
      glyphs : [[6, top + 7] as const, [6, lane + tall / 2] as const],
      heads  : headsOf(group, 18, top + 11, width),
      plan   : curve.plan,
      rows   : curve.rows,
      steps  : { ...stepPartsOf(group), x: 18, y: top + 25 }
    }
  })

  return {
    folded : { curves: 0, finals: 0 },
    height : b2 + LANES.foot,
    lanes  : lanes,
    opened : 1,
    shares : sharesAxis(s0, s1, b2 + 2, lanes.map(lane => lane.finals.span)),
    sides  : null,
    steps  : steps
  }
}

/**
 * Lays out the steps' axis from `left` to `right` under lanes spanning `top`
 * to `bottom`, a gridline at every half million up to `last`, every one
 * labeled from 240px and the ends alone under it, and its title over two lines
 * under 230px.
 */
function stepsAxis(left: number, right: number, top: number, bottom: number, last: number): Axis {
  const x      = (step: number) => round(left + step / last * (right - left))
  const steps  = multiplesOf(500_000, last)
  const shown  = right - left >= 240 ? steps : [steps[0]!, steps.at(-1)!]
  const titles = right - left < 230 ? ['Environment steps', '(millions)'] : ['Environment steps (millions)']
  return {
    grid   : steps.map(step => `M${x(step)},${round(top)}V${round(bottom)}`).join(''),
    labels : shown.map((step, n) => ({
      anchor : n === 0 ? 'start' : n === shown.length - 1 && step !== 0 ? 'end' : 'middle',
      text   : String(step / 1_000_000),
      x      : x(step),
      y      : bottom + 16
    })),
    titles : titles.map((text, n) =>
      ({ anchor: 'middle', text, x: round((left + right) / 2), y: bottom + 34 + n * 16 }))
  }
}

/**
 * Lays out the shares' axis from `left` to `right` at the foot `y`, gridlines
 * down each of `spans`, every quarter labeled from 220px and every half under
 * it, and its title over two lines under 200px.
 */
function sharesAxis(
  left  : number,
  right : number,
  y     : number,
  spans : readonly (readonly [number, number])[]
): Axis {
  const x      = (share: number) => round(left + share * (right - left))
  const shares = right - left < 220 ? [0, 0.5, 1] : [0, 0.25, 0.5, 0.75, 1]
  const titles = right - left < 200
    ? ['Last evaluation', '(% reaching it)']
    : ['Last evaluation (% reaching it)']
  return {
    grid   : spans
      .flatMap(([top, tall]) =>
        [0, 0.25, 0.5, 0.75, 1].map(share => `M${x(share)},${round(top)}V${round(top + tall)}`))
      .join(''),
    labels : shares.map((share, n) => ({
      anchor : n === 0 ? 'start' : n === shares.length - 1 ? 'end' : 'middle',
      text   : `${share * 100}%`,
      x      : x(share),
      y      : y + 14
    })),
    titles : titles.map((text, n) =>
      ({ anchor: 'middle', text, x: round((left + right) / 2), y: y + 32 + n * 16 }))
  }
}

/**
 * Lays out one group's lane at the height `lane` from the parts each layout
 * places: its rows from `x0` to `x1` up to the step `last`, its plan tick
 * where any run stopped short, its last evaluation from `s0` to `s1`, its
 * verdicts from `factsX` at `factsY`, and its tab centered on `tabX`.
 */
function laneOf(group: Group, at: LanePlaces): Omit<Lane, 'glyphs' | 'heads' | 'steps'> {
  const { factsX, factsY, last, lane, s0, s1, tabX, x0, x1 } = at
  const x       = (step: number) => x0 + step / last * (x1 - x0)
  const fx      = (share: number) => round(s0 + share * (s1 - s0))
  const rowY    = (k: number) => lane + k * (LANES.row + LANES.rowGap)
  const between = (estimate: Estimate) =>
    (estimate.interval ?? [estimate.value, estimate.value]).map(share => fx(share)) as [number, number]
  const bedroom = group.comparison.bedroom

  return {
    bells  : group.runs.map((run, k) => ({
      from : fx(run.baseline.reached),
      to   : fx(run.scores.at(-1)!.reached),
      y    : rowY(k) + LANES.row / 2
    })),
    finals : {
      interval : between(group.comparison.reached),
      mean     : fx(group.comparison.reached.value),
      random   : { interval: between(group.comparison.baseline), mean: fx(group.comparison.baseline.value) },
      span     : [lane - 4, at.height + 8]
    },
    group : group,
    odds  : [
      oddsLine(group.comparison.beats, 'random', factsX, factsY + 9),
      ...bedroom ? [oddsLine(bedroom, 'bedroom', factsX, factsY + 29)] : []
    ],
    plan : planOf(group, lane, x),
    rows : rowsOf(group, lane, x0, x1, x),
    tab  : tabOf(group.comparison.beats, tabX, lane)
  }
}

/**
 * Where `laneOf` places a lane's parts.
 */
interface LanePlaces {
  factsX : number
  factsY : number
  height : number
  lane   : number
  last   : number
  s0     : number
  s1     : number
  tabX   : number
  x0     : number
  x1     : number
}

/**
 * Lays out the tab a folded last evaluation keeps, centered on `x` beside the
 * lane at `lane`: the verdict against random presses, its odds, and what it
 * compares against.
 */
function tabOf(estimate: Estimate, x: number, lane: number): OddsLine {
  const verdict = verdictOf(estimate)
  return {
    label   : { anchor: 'middle', text: 'VS RANDOM', x, y: lane + 41 },
    odds    : oddsOf(estimate, x - 30, lane + 23, 60),
    verdict : verdict,
    word    : { anchor: 'middle', text: WORDS.random[verdict], x, y: lane + 12 }
  }
}

/**
 * The figure's head for a lane, the group's name in capitals and the
 * interquartile mean of its share reaching the goal with its interval,
 * at `x` and `y` with the figure under the name or at `end` on its line.
 */
function headsOf(group: Group, x: number, y: number, end: number | null): PlotLabel[] {
  const figure = percent(group.comparison.reached)
  return [
    { anchor: 'start', text: capsOf(group), x, y },
    end === null
      ? { anchor: 'start', text: figure, x, y: y + 15 }
      : { anchor: 'end', text: figure, x: end, y }
  ]
}
