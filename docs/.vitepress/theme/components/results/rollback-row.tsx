import { type PropType, type VNode, defineComponent, ref } from 'vue'

import {
  PHONE, type RollbackCounts, type RollbackFlag, type RollbackLayout,
  type RollbackSetting, TRACK, keptOf, pressesText, xOf
} from '../../../lib/results/rollback.ts'
import { markOf }        from '../../../lib/results/rollback-marks.ts'
import { fixed }         from '../../../lib/widgets/numbers.ts'
import { useDrawnWidth } from '../../../lib/widgets/width.ts'
import * as plots        from '../kit/plots.tsx'

/**
 * Computes the CSS width style for one rollback or deepest-depth bar.
 */
function barWidth(value: number, most: number): { inlineSize: string } {
  return { inlineSize: most === 0 || value === 0 ? '0%' : `${Math.max(2, 100 * value / most)}%` }
}

/**
 * Draws the presses axis under the last flag's track `width` wide whose seeds
 * end at `top`.
 */
function drawAxis(laid: RollbackLayout, top: number, width: number): VNode[] {
  return [
    plots.drawAxis(`M${TRACK.left},${top + 1}H${width - TRACK.right}`),
    ...laid.ticks.map((tick, index) => plots.drawLabel({
      anchor : index === 0 ? 'start' : 'middle',
      text   : pressesText(tick),
      x      : index === 0 ? TRACK.left : xOf(tick, width, laid.least, laid.end),
      y      : top + 15
    })),
    plots.drawLabel({ anchor: 'end', text: 'NOT SET', x: width, y: top + 15 })
  ]
}

/**
 * Draws seed `k`'s block of paired bars: its rollbacks and its deepest depth
 * under each range up to the current cursor.
 */
export function drawSeed(laid: RollbackLayout, k: number, counts: RollbackCounts): VNode[] {
  return [
    <span class="font-code text-label font-semibold tracking-caps text-ink">
      {`SEED ${laid.seeds[k]}`}
    </span>,
    ...(['ROLLBACKS', 'DEEPEST'] as const).map((part, index) => (
      <div class="grid gap-1">
        <span class="font-code text-label tracking-caps text-quiet">{part}</span>
        {laid.settings.map((setting: RollbackSetting, s: number) => (
          <span class="results-rollback-bar-row">
            <span class={['results-rollback-bar', setting.ink]}>
              <span
                class="results-rollback-grow"
                style={barWidth(counts[s]![index]!, index ? laid.deepest : laid.most)}
              />
            </span>
            <span class={['font-code text-label tabular-nums', setting.text]}>
              {counts[s]![index]!}
            </span>
          </span>
        ))}
      </div>
    ))
  ]
}

/**
 * Draws one seed's paired dots and connecting line along a flag's track.
 */
function drawSeedTrack(
  flag   : RollbackFlag,
  laid   : RollbackLayout,
  k      : number,
  geom   : { cursor: number, done: boolean, off: number, t: number, w: number, y: number }
): VNode {
  const { cursor, done, off, t, w, y } = geom
  const xs = laid.settings.map((_, s) => {
    const at = flag.presses[s]![k]!
    return at !== null && at <= t
      ? xOf(at, w, laid.least, laid.end)
      : done ? xOf(null, w, laid.least, laid.end) : cursor
  })
  return (
    <g>
      {plots.drawLabel({ anchor: 'start', text: `S${laid.seeds[k]}`, x: 0, y: y + 4 })}
      <path
        class="fill-none stroke-quiet"
        d={`M${xs[1]!.toFixed(1)},${y}H${xs[0]!.toFixed(1)}`}
        opacity={0.6}
        stroke-width={1.5}
      />
      {laid.settings.map((setting, s) => {
        const at = flag.presses[s]![k]!
        return at !== null && at <= t ? (
          <circle
            class={['results-rollback-land fill-current', setting.ink]}
            cx={xs[s]}
            cy={y + (s ? off : -off)}
            key={`set${s}`}
            r={3.5}
          />
        ) : (
          <circle
            class={['fill-none stroke-current', setting.ink]}
            cx={xs[s]}
            cy={y + (done ? (s ? off : -off) : s ? 2 + off : -2 - off)}
            key={`run${s}`}
            r={3}
            stroke-width={1.5}
          />
        )
      })}
    </g>
  )
}

/**
 * Draws a flag's stats column: probability of sooner, p-value, and live seed
 * counts while racing or whenever any seed never set the flag.
 */
function drawStats(
  flag   : RollbackFlag,
  laid   : RollbackLayout,
  set    : readonly number[],
  done   : boolean,
  missed : boolean
): VNode {
  return (
    <span class="results-rollback-stats font-code text-label tracking-caps tabular-nums text-quiet">
      <span>{`SOONER ${fixed(flag.chance * 100, 0)}%`}</span>
      <span class={keptOf(flag) ? 'font-semibold text-denim-text' : undefined}>
        {`P ${fixed(flag.p, 3)}`}
      </span>
      {done && !missed ? null : (
        <span class="grid">
          <span class="whitespace-nowrap text-denim-text">
            {`DOUBLING ${set[0]} OF ${laid.seeds.length}`}
          </span>
          <span class="whitespace-nowrap">{`FIXED ${set[1]} OF ${laid.seeds.length}`}</span>
        </span>
      )}
    </span>
  )
}

interface TrackGeom {
  cursor : number
  done   : boolean
  gap    : number
  h      : number
  missed : boolean
  off    : number
  t      : number
  tall   : number
  w      : number
}

/**
 * Draws the SVG track of one flag row: optional `NOT SET` lane, live cursor
 * line, every seed's paired dots, and the bottom axis on the last row.
 */
function drawTrackSvg(
  flag : RollbackFlag,
  laid : RollbackLayout,
  last : boolean,
  geom : TrackGeom
): VNode {
  const { cursor, done, gap, h, missed, off, t, tall, w } = geom
  return (
    <svg {...plots.SVG} viewBox={`0 0 ${w} ${h}`}>
      {missed ? (
        <rect
          class="fill-rule"
          height={tall - 4}
          opacity={0.5}
          rx={2}
          width={TRACK.right - 8}
          x={w - TRACK.right + 4}
          y={2}
        />
      ) : null}
      {done ? null : (
        <path
          class="fill-none stroke-quiet"
          d={`M${cursor.toFixed(1)},0V${tall}`}
          stroke-dasharray="2 3"
          stroke-width={1}
        />
      )}
      {laid.seeds.map((_, k) =>
        drawSeedTrack(flag, laid, k, { cursor, done, off, t, w, y: TRACK.top + gap * k }))}
      {last ? drawAxis(laid, tall, w) : null}
    </svg>
  )
}

/**
 * One flag's row at `t` presses: each seed's runs riding the cursor until each
 * sets the flag, then landing as a solid dot in its range's ink.
 */
export const RollbackFlagRow = defineComponent({
  name  : 'RollbackFlagRow',
  props : {
    flag : { required: true, type: Object as PropType<RollbackFlag> },
    laid : { required: true, type: Object as PropType<RollbackLayout> },
    last : { default: false, type: Boolean },
    t    : { required: true, type: Number }
  },
  setup : props => {
    const box   = ref<HTMLElement>()
    const width = useDrawnWidth(box, 200)

    return () => {
      const { flag, laid, last, t } = props
      const w      = width.value
      const phone  = w < PHONE.under
      const gap    = phone ? PHONE.gap : TRACK.gap
      const off    = phone ? PHONE.off : 0
      const tall   = TRACK.top * 2 + gap * (laid.seeds.length - 1)
      const h      = tall + (last ? 20 : 0)
      const done   = t >= laid.end
      const cursor = xOf(Math.min(t, laid.end), w, laid.least, laid.end)
      const set    = laid.settings.map((_, s) =>
        flag.presses[s]!.filter(at => at !== null && at <= t).length)
      const missed = flag.set[0] + flag.set[1] < laid.seeds.length * 2
      const wake   = set[0]! + set[1]! > 0 ? 'results-rollback-woke' : 'results-rollback-asleep'

      return (
        <li class={['results-rollback-flag', flag === laid.goal ? 'results-rollback-goal' : null]}>
          <span class={['results-rollback-name flex min-w-0 items-center gap-2', wake]}>
            <span aria-hidden="true" class="results-rollback-sprite" innerHTML={markOf(flag.event)} />
            <span class="font-code text-label font-semibold tracking-caps text-ink">{flag.short}</span>
          </span>
          {drawStats(flag, laid, set, done, missed)}
          <div class="results-rollback-track-box relative min-w-0" ref={box} style={{ height: `${h}px` }}>
            {drawTrackSvg(flag, laid, last, { cursor, done, gap, h, missed, off, t, tall, w })}
          </div>
        </li>
      )
    }
  }
})
