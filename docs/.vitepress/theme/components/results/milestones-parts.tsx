import { glyphOf } from '../../../lib/results/marks.ts'
import * as milestones from '../../../lib/results/milestones.ts'
import type { Options } from '../../../lib/widgets/choice.ts'
import { HUES } from '../kit/hues.ts'
import { DETAIL } from '../kit/widget.ts'

const GLYPH = 'grid size-4 flex-none place-items-center *:size-mark-art'
const CHIP = 'results-milestones-seed font-code text-label leading-none tabular-nums'

const LABELS = {
  ahead: 'Ahead (0%)',
  flags: 'Flags 1–7',
  frontier: 'Frontier',
  next: 'Next flag',
  previous: 'Previous flag',
  reached: 'Reached',
  seeds: 'Per-seed episode counts',
  stepper: 'Step through the seven milestone flags'
}

/**
 * Draws the chevron inside the previous or next step button.
 */
function drawChevron(direction: 'next' | 'previous') {
  const d = direction === 'previous' ? 'M7.5 2.5L4 6l3.5 3.5' : 'M4.5 2.5L8 6l-3.5 3.5'
  return (
    <svg aria-hidden="true" fill="none" height="14" viewBox="0 0 12 12" width="14">
      <path d={d} stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" />
    </svg>
  )
}

/**
 * Draws the circular radial arc dial for one group at the chosen flag, using a
 * dashed track at 0%, a visibly notched arc for partial shares such as 99%,
 * and a full closed circle at 100%.
 */
function drawRing(share: number, reached: number, total: number) {
  const { center, circumference, radius, size } = milestones.RING
  const arc = milestones.arcOf(share, reached, total)
  return (
    <svg aria-hidden="true" class="results-milestones-ring-svg" viewBox={`0 0 ${size} ${size}`}>
      <circle
        class="results-milestones-track"
        cx={center}
        cy={center}
        fill="none"
        r={radius}
        stroke="var(--color-rule)"
        stroke-dasharray={share === 0 ? '4 4' : undefined}
        stroke-width="5"
      />
      {arc > 0 ? (
        <circle
          class="results-milestones-arc"
          cx={center}
          cy={center}
          fill="none"
          r={radius}
          stroke="currentColor"
          stroke-dasharray={`${arc.toFixed(2)} ${Math.max(0, circumference - arc).toFixed(2)}`}
          stroke-linecap="round"
          stroke-width="5.5"
          transform={`rotate(-90 ${center} ${center})`}
        />
      ) : null}
    </svg>
  )
}

/**
 * Draws one step button in the milestone rail, preceded by the dashed frontier
 * divider when `idx` equals `splitAt`.
 */
function drawStep(item: milestones.Stop, idx: number, furthest: number, splitAt: number, props: object) {
  const hit = idx <= furthest
  return (
    <>
      {idx === splitAt ? (
        <div aria-hidden="true" class="results-milestones-frontier">
          <span class="results-milestones-frontier-tag font-code font-semibold uppercase">
            {LABELS.frontier}
          </span>
        </div>
      ) : null}
      <button
        {...props}
        aria-label={`Flag ${idx + 1}: ${item.name}`}
        class={['results-milestones-step focus-ring', hit ? 'results-milestones-step-hit' : null]}
        type="button"
      >
        <span class="results-milestones-step-pip font-code text-label leading-none font-semibold tabular-nums">
          {`${idx + 1}`}
        </span>
        <span class="results-milestones-step-caption font-body font-medium">{item.name}</span>
      </button>
    </>
  )
}

/**
 * Draws the previous/next navigation buttons beside the mobile step readout.
 */
function drawNav(n: number, total: number, reached: boolean, move: (delta: number) => void) {
  const status = reached ? LABELS.reached : LABELS.ahead
  return (
    <div class="results-milestones-nav-row">
      <span class="results-milestones-nav-label font-code text-label leading-none font-medium tabular-nums">
        {`Step ${n + 1} of ${total} · ${status}`}
      </span>
      <div class="results-milestones-nav">
        <button
          aria-label={LABELS.previous}
          class="results-milestones-nav-btn focus-ring"
          disabled={n === 0}
          onClick={() => move(-1)}
          type="button"
        >
          {drawChevron('previous')}
        </button>
        <button
          aria-label={LABELS.next}
          class="results-milestones-nav-btn focus-ring"
          disabled={n === total - 1}
          onClick={() => move(1)}
          type="button"
        >
          {drawChevron('next')}
        </button>
      </div>
    </div>
  )
}

/**
 * Draws the top seven-flag stepper rail, frontier divider, and previous/next
 * controls.
 */
export function drawRail(
  data: milestones.Milestones,
  stepChoice: Options<string>,
  stepValues: readonly string[],
  n: number,
  move: (delta: number) => void
) {
  const splitAt = milestones.frontierAt(data.furthest, data.stops.length)
  const stepColumns = milestones.stepColumnsOf(data.furthest, data.stops.length)
  return (
    <div class="results-milestones-rail">
      <div
        {...stepChoice.root.value}
        aria-label={LABELS.stepper}
        class="results-milestones-steps"
        style={{ gridTemplateColumns: stepColumns }}
      >
        {data.stops.map((item, idx) =>
          drawStep(item, idx, data.furthest, splitAt, stepChoice.item(stepValues[idx]!))
        )}
      </div>
      {drawNav(n, data.stops.length, n <= data.furthest, move)}
    </div>
  )
}

/**
 * Draws the focal flag placard with its pixel sprite, location, title, and
 * plain summary.
 */
export function drawPlacard(data: milestones.Milestones, n: number) {
  const stop = data.stops[n]!
  return (
    <div aria-live="polite" class="results-milestones-placard">
      <span aria-hidden="true" class="results-milestones-sprite" innerHTML={stop.mark} />
      <div class="results-milestones-placard-text">
        <span class="font-code text-label leading-none font-medium text-quiet tabular-nums">
          {`Flag ${n + 1} of ${data.stops.length} · ${stop.place}`}
        </span>
        <span class="font-body text-title leading-tight font-semibold text-ink">{stop.name}</span>
        <span class="font-body text-small leading-snug text-quiet">
          {milestones.takeawayOf(data.groups, n)}
        </span>
      </div>
    </div>
  )
}

/**
 * Draws one group's clickable radial arc dial button for flag `n`.
 */
export function drawDial(entry: milestones.Reached, stops: number, n: number, props: object) {
  const { group } = entry
  const share = entry.shares[n]!
  const summary = `${milestones.episodesOf(entry, n)}, ${milestones.runsOf(entry, n)}`
  return (
    <button
      {...props}
      aria-label={
        `${group.name}: ${milestones.percentOf(share)}, ${summary}, ` +
        `reached ${entry.frontier + 1} of ${stops} flags`
      }
      class={['results-milestones-dial focus-ring', HUES[group.hue].text]}
      title={`${group.name}: ${milestones.episodesOf(entry, n)}`}
      type="button"
    >
      <span class="results-milestones-ring-wrap">
        {drawRing(share, entry.counts[n]!, entry.episodes)}
        <span
          class={[
            'results-milestones-ring-val font-code text-small leading-none font-semibold tabular-nums',
            share > 0 ? 'text-ink' : 'text-quiet'
          ]}
        >
          {milestones.percentOf(share)}
        </span>
      </span>
      <span class="results-milestones-dial-meta">
        <span class="results-milestones-who">
          <span aria-hidden="true" class={GLYPH} innerHTML={glyphOf(group)} />
          <span class="results-milestones-dial-name font-code font-semibold uppercase">{group.name}</span>
        </span>
        <span class={[DETAIL, 'results-milestones-dial-detail']}>
          <span>{milestones.runsOf(entry, n)}</span>
          <span aria-hidden="true" class="results-milestones-dial-sep">
            {' · '}
          </span>
          <span>{`${entry.frontier + 1}/${stops}`}</span>
        </span>
      </span>
    </button>
  )
}

/**
 * Draws one seed's episode count chip inside the docked profile tray, marking
 * partial misses.
 */
function drawSeed(run: milestones.Seeded, n: number, hue: string) {
  const hit = run.counts[n]!
  const miss = hit > 0 && hit < run.episodes
  return (
    <span class={[CHIP, miss ? 'results-milestones-seed-miss' : null]} data-miss={miss ? 'true' : undefined}>
      <span class="text-quiet">{`S${run.seed}`}</span>
      <span class={hit > 0 ? hue : 'text-quiet'}>{`${hit}/${run.episodes}`}</span>
    </span>
  )
}

/**
 * Draws the docked profile tray for `focused` at flag `n`: group identity,
 * seven-flag reach strip, and per-seed episode chips.
 */
export function drawTray(focused: milestones.Reached, stops: readonly milestones.Stop[], n: number) {
  const hue = HUES[focused.group.hue].text
  return (
    <section aria-live="polite" class="results-milestones-tray">
      <div class="results-milestones-tray-who">
        <span class={['results-milestones-who', hue]}>
          <span aria-hidden="true" class={GLYPH} innerHTML={glyphOf(focused.group)} />
          <span class="font-code text-label leading-none font-semibold tracking-caps uppercase">
            {focused.group.name}
          </span>
        </span>
        <span class={DETAIL}>{`${milestones.episodesOf(focused, n)} on flag ${n + 1}`}</span>
      </div>
      <div
        aria-label={
          `${focused.group.name} reached ${focused.frontier + 1} of ${stops.length} flags ` +
          'at its last evaluation'
        }
        class={['results-milestones-spark', hue]}
        role="img"
      >
        <span aria-hidden="true" class="font-code text-label leading-none text-quiet">
          {LABELS.flags}
        </span>
        {stops.map((_, idx) => (
          <span
            aria-hidden="true"
            class={[
              'results-milestones-spark-pip',
              focused.counts[idx]! > 0 ? 'results-milestones-spark-pip-hit' : null,
              idx === n ? 'results-milestones-spark-pip-cur' : null
            ]}
          />
        ))}
      </div>
      <div aria-label={LABELS.seeds} class="results-milestones-seeds" role="group">
        {focused.seeds.map((run) => drawSeed(run, n, hue))}
      </div>
    </section>
  )
}
