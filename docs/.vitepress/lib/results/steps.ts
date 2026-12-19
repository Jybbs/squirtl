import { round }                                  from '../drawing/plot.ts'
import { LANES, type PlanMark, type SeedRow, shadeOf } from './lanes.ts'
import { AGENTS, type Group, stepsOf }              from './results.ts'

/**
 * Estimates the width of `text` in the code face at the label size, 11 px at
 * its 0.6 em advance, adding the capitals' 0.08 em tracking where `caps` holds.
 */
export const codeWidth = (text: string, caps = true) => text.length * (6.6 + (caps ? 0.88 : 0))

/**
 * Names `group` in the code face's capitals, its agent and its start.
 */
export function capsOf(group: Group): string {
  return `${AGENTS[group.agent].short} · ${group.curriculum ? 'CURRICULUM' : 'BEDROOM'}`
}

/**
 * Reads the last-evaluation step label parts for `group`: its runs' last
 * evaluation steps, and the planned steps its short runs fell short of, or
 * `null` where every run reached its plan.
 */
export function stepPartsOf(group: Group): { of: string | null, value: string } {
  const short = group.runs.filter(run => run.step < run.planned)
  return {
    of    : short.length > 0 ? stepsOf(short.map(run => run.planned)) : null,
    value : stepsOf(group.runs.map(run => run.step))
  }
}

/**
 * Reads the width of the name column in a side-by-side figure of `groups` at
 * `width` pixels, widening past `LANES.label` where a lane's name and step
 * line need more room before the learning curves.
 */
export function labelWidth(groups: readonly Group[], width: number): number {
  const beside = width >= LANES.beside
  const widest = Math.max(
    0,
    ...groups.map(group => {
      const { of, value } = stepPartsOf(group)
      const steps         = codeWidth(`LAST ${value}${of ? ` OF ${of}` : ''}`, false)
      return beside ? 18 + codeWidth(capsOf(group)) + 10 + steps : 18 + steps
    })
  )
  return Math.max(LANES.label, Math.ceil(widest + 12))
}

/**
 * Lays out each seed's row of `group` from `x0` to `x1` along the scale `x`,
 * starting at `lane`, including its dotted unrun span where the run stopped
 * short of its planned steps.
 */
export function rowsOf(
  group : Group,
  lane  : number,
  x0    : number,
  x1    : number,
  x     : (step: number) => number
): SeedRow[] {
  return group.runs.map((run, k) => {
    const y    = lane + k * (LANES.row + LANES.rowGap)
    const from = x(run.step) + 1.5
    return {
      cells : run.scores.map((score, i) => {
        const start = x(i === 0 ? 0 : run.scores[i - 1]!.step)
        return {
          shade : shadeOf(score.reached),
          width : round(Math.max(0.5, x(score.step) - start - 1)),
          x     : round(start + 0.5)
        }
      }),
      clip  : { width: round(x1 - x0 + 4), x: round(x0 - 2), y: y - 1 },
      hatch : group.curriculum ? { width: round(x(run.step) - x0), x: x0 } : null,
      order : k,
      unrun : run.step < run.planned
        ? { width: round(Math.max(0, x(run.planned) - from)), x: round(from) }
        : null,
      y : round(y)
    }
  })
}

/**
 * Lays out the Brick Red plan tick at the planned step of `group`'s short runs,
 * running four pixels past the top and foot of the lane starting at `lane`, or
 * `null` where every run reached its planned steps.
 */
export function planOf(group: Group, lane: number, x: (step: number) => number): PlanMark | null {
  const short = group.runs.filter(run => run.step < run.planned)
  if (short.length === 0) return null
  const last = lane + (group.runs.length - 1) * (LANES.row + LANES.rowGap)
  return {
    bottom : round(last + LANES.row + 4),
    top    : round(lane - 4),
    x      : round(x(Math.max(...short.map(run => run.planned))))
  }
}
