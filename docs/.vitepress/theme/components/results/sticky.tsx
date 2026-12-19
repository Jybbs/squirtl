import { type PropType, defineComponent } from 'vue'

import { COMMITTED, type Results } from '../../../lib/results/results.ts'
import * as sticky                 from '../../../lib/results/sticky.ts'
import { DETAIL, LABEL }           from '../kit/widget.ts'

/**
 * The classes of the widget's parts: the takeaway heading and sentence, each
 * agent's lane and its header, the tile grid and each seed's tile, the share
 * figure, and the steps line beneath it.
 */
const PARTS = {
  figure  : 'font-code text-body leading-none font-medium tabular-nums text-ink @sm:text-figure',
  head    : 'm-0 font-body text-say leading-snug font-semibold text-balance text-ink',
  header  : 'flex flex-wrap items-baseline justify-between gap-2',
  lane    : 'grid gap-2',
  missing : 'font-code text-small leading-none text-quiet',
  says    : 'm-0 font-body text-small leading-normal text-quiet',
  steps   : 'min-h-4 font-code text-small leading-none text-quiet tabular-nums',
  summary : 'font-code text-small leading-none text-quiet tabular-nums',
  tile    : 'results-sticky-seed grid justify-items-center gap-1 rounded-1 bg-lift px-1 py-2',
  tiles   : 'grid grid-cols-2 gap-1 @sm:grid-cols-5'
}

/**
 * Draws one seed's sticky-action tile at its last evaluation: its seed, its
 * share reaching the goal (or `Not recorded` for runs recorded before sticky
 * actions were added), and its mean steps to the goal.
 */
function drawTile(seed: sticky.StickySeed) {
  return (
    <div class={PARTS.tile} data-recorded={seed.recorded ? '' : undefined}>
      <span class={DETAIL}>{`Seed ${seed.seed}`}</span>
      <span class={seed.recorded ? PARTS.figure : PARTS.missing}>
        {sticky.shareText(seed.reached)}
      </span>
      <span class={PARTS.steps}>{sticky.stepsText(seed.steps, seed.recorded)}</span>
    </div>
  )
}

/**
 * Each agent's sticky-action results at its last evaluation under the takeaway
 * heading: one lane per agent-and-start group naming its interquartile mean
 * share reaching the goal and steps to it, over a tile per seed. Runs recorded
 * before sticky actions were added stand as `Not recorded`, and the widget
 * draws nothing until a run is committed under `docs/runs/`.
 */
export const ResultsSticky = defineComponent({
  name  : 'ResultsSticky',
  props : { results: { default: () => COMMITTED, type: Object as PropType<Results> } },
  setup : props => {
    const laid = sticky.stickyOf(props.results)
    if (laid === null) return () => null

    return () => (
      <div class="@container grid gap-4">
        <div class="grid gap-1">
          <p class={PARTS.head}>{laid.takeaway.head}</p>
          <p class={PARTS.says}>{laid.takeaway.says}</p>
        </div>
        {laid.lanes.map(lane => (
          <section class={PARTS.lane}>
            <div class={PARTS.header}>
              <span class={LABEL}>{lane.group.name}</span>
              <span class={PARTS.summary}>{sticky.laneSummary(lane)}</span>
            </div>
            <div class={PARTS.tiles}>{lane.seeds.map(seed => drawTile(seed))}</div>
          </section>
        ))}
      </div>
    )
  }
})
