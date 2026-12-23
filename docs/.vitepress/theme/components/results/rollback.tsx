import * as slider from '@zag-js/slider'
import { normalizeProps, useMachine } from '@zag-js/vue'
import {
  type PropType,
  type Ref,
  type VNode,
  computed,
  defineComponent,
  onBeforeUnmount,
  ref,
  useId
} from 'vue'

import { COMMITTED } from '../../../lib/results/results.ts'
import {
  RACE,
  type RollbackComparison,
  type RollbackLayout,
  countsOf,
  pressesAt,
  pressesText,
  rollbackOf
} from '../../../lib/results/rollback.ts'
import { blueAt } from '../../../lib/results/rollback-marks.ts'
import { useMotion } from '../../../lib/widgets/motion.ts'
import { LABEL, LIST } from '../kit/widget.ts'
import { RollbackFlagRow, drawSeed } from './rollback-row.tsx'

/**
 * The classes of the Play / Pause control, matching the site's seed switches.
 */
const PLAY =
  'focus-ring rounded-1 border-hairline border-rule bg-lift px-2 py-1 font-code text-label ' +
  'leading-snug font-semibold tracking-caps uppercase text-quiet transition-colors ' +
  'hover:border-ink hover:text-ink motion-reduce:transition-none ' +
  'data-[state=on]:border-ink data-[state=on]:text-ink'

/**
 * Draws the ranges' key row above the race bar.
 */
function drawKey(laid: RollbackLayout): VNode {
  return (
    <div class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
      <span class="flex gap-3 font-code text-label font-semibold tracking-caps">
        {laid.settings.map((setting) => (
          <span class={['flex items-center gap-1', setting.text]}>
            <span aria-hidden="true" class={['results-rollback-dot rounded-full', setting.ink]} />
            {setting.short}
          </span>
        ))}
      </span>
    </div>
  )
}

/**
 * Draws the race bar: Play / Pause button, Zag.js scrub slider with Blue's
 * walking sprite thumb, and tabular presses readout.
 */
function drawRace(
  api: ReturnType<typeof slider.connect>,
  at: number,
  playing: boolean,
  shown: number,
  play: () => void
): VNode {
  return (
    <div class="results-rollback-race">
      <button
        aria-pressed={playing}
        class={[PLAY, 'results-rollback-play']}
        data-state={playing ? 'on' : 'off'}
        onClick={play}
        type="button"
      >
        {playing ? 'PAUSE' : 'PLAY'}
      </button>
      <div {...api.getRootProps()} class="results-rollback-slider">
        <div {...api.getControlProps()} class="results-rollback-control">
          <div {...api.getTrackProps()} class="results-rollback-track rounded-full">
            <div {...api.getRangeProps()} class="results-rollback-range rounded-full" />
          </div>
          <div {...api.getThumbProps({ index: 0 })} class="results-rollback-thumb focus-ring">
            <svg
              aria-hidden="true"
              class="results-rollback-blue"
              innerHTML={blueAt(at, RACE.steps)}
              shape-rendering="crispEdges"
              viewBox="0 0 16 16"
            />
          </div>
        </div>
      </div>
      <span class="results-rollback-at font-code text-label font-semibold tracking-caps tabular-nums text-ink">
        {`${pressesText(shown)} PRESSES`}
      </span>
    </div>
  )
}

/**
 * Draws the two-part body: flag race rows and per-seed rollback bars.
 */
function drawBody(laid: RollbackLayout, t: number): VNode {
  return (
    <div class="results-rollback-grid">
      <div class="results-rollback-bars grid content-start gap-3">
        <span class={LABEL}>Each seed’s rollbacks and deepest depth so far</span>
        <ol class={[LIST, 'results-rollback-seeds']}>
          {laid.seeds.map((_, k) => (
            <li class="results-rollback-seed">{drawSeed(laid, k, countsOf(laid.runs, k, t))}</li>
          ))}
        </ol>
      </div>
      <div class="grid min-w-0 content-start gap-3">
        <span class={LABEL}>Each seed’s presses to each flag, fixed range to doubling</span>
        <ol class={[LIST, 'grid gap-2']}>
          {laid.flags.map((flag, i) => (
            <RollbackFlagRow flag={flag} laid={laid} last={i === laid.flags.length - 1} t={t} />
          ))}
        </ol>
      </div>
    </div>
  )
}

/**
 * Sweeps the slider's value from where it stands to the run's end, jumping
 * between the two ends under reduced motion.
 */
function useSweep(value: Ref<number[]>) {
  const playing = ref(false)
  const animate = useMotion()
  let frame = 0

  const stop = () => {
    cancelAnimationFrame(frame)
    playing.value = false
  }

  const play = () => {
    if (playing.value) {
      stop()
      return
    }
    if (!animate.value) {
      value.value = [value.value[0]! >= RACE.steps ? 0 : RACE.steps]
      return
    }
    const from = value.value[0]! >= RACE.steps ? 0 : value.value[0]!
    const start = performance.now() - (from / RACE.steps) * RACE.length
    playing.value = true
    const step = (now: number) => {
      const at = Math.min(RACE.steps, Math.round(((now - start) / RACE.length) * RACE.steps))
      value.value = [at]
      if (at < RACE.steps) frame = requestAnimationFrame(step)
      else playing.value = false
    }
    frame = requestAnimationFrame(step)
  }

  onBeforeUnmount(stop)
  return { play, playing, stop }
}

/**
 * Drives the Play / Pause animation loop and Zag.js scrub slider for a
 * rollback race comparison.
 */
function useRace(laid: { readonly value: RollbackLayout | null }) {
  const value = ref<number[]>([RACE.steps])
  const id = useId()
  const { play, playing, stop } = useSweep(value)

  const service = useMachine(
    slider.machine,
    computed(() => {
      const least = laid.value?.least ?? 10_000
      const end = laid.value?.end ?? 1_200_000
      return {
        'aria-label': ['Presses'],
        getAriaValueText: ({ value: at }: slider.ValueTextDetails) =>
          `${pressesText(pressesAt(at, least, end))} presses`,
        id: id,
        max: RACE.steps,
        min: 0,
        onValueChange: ({ value: next }: slider.ValueChangeDetails) => {
          if (playing.value) stop()
          value.value = next
        },
        thumbAlignment: 'center' as const,
        value: value.value
      }
    })
  )

  return { api: computed(() => slider.connect(service, normalizeProps)), play, playing, value }
}

/**
 * Compares doubling a search group's rollback range against keeping it fixed
 * across seeds 1 to 5 as a race along the presses: a Play button and scrub
 * control with Blue's walking sprite run every seed from the first press to
 * the run's end, each run landing as a solid dot when it sets a flag while the
 * flag's sprite wakes and each seed's rollback and deepest-depth bars count up.
 * Draws nothing unless given `comparison`, since `squirtl.docs.results` leaves
 * out every search and writes no `rollback`.
 */
export const ResultsRollback = defineComponent({
  name: 'ResultsRollback',
  props: {
    comparison: {
      default: () => COMMITTED.rollback ?? null,
      type: Object as PropType<RollbackComparison | null>
    }
  },
  setup: (props) => {
    const laid = computed(() => rollbackOf(props.comparison))
    const { api, play, playing, value } = useRace(laid)

    return () => {
      const current = laid.value
      if (current === null) return null

      const at = value.value[0]!
      const t = pressesAt(at, current.least, current.end)
      const shown = t >= 1000 ? Math.round(t / 1000) * 1000 : Math.round(t)

      return (
        <div class="@container grid gap-5">
          <p class="m-0 font-display text-title leading-tight font-medium text-ink">
            {current.verdict.title}
          </p>
          {drawKey(current)}
          {drawRace(api.value, at, playing.value, shown, play)}
          {drawBody(current, t)}
        </div>
      )
    }
  }
})
