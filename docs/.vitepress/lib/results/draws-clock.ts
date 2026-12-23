import { type ComputedRef, type Ref, computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { useMotion } from '../widgets/motion.ts'
import { type DrawsComparison, pressesToSlider, sliderToPresses } from './draws.ts'
import { totalRoomSquaresAt } from './draws-rooms.ts'

const SWEEP_MS = 5400
const HOLD_MS = 1800
const CYCLE_MS = SWEEP_MS + HOLD_MS

function sweepPresses(elapsed: number, end: number): number {
  const cycle = ((elapsed % CYCLE_MS) + CYCLE_MS) % CYCLE_MS
  return cycle >= SWEEP_MS ? end : Math.round(end * (cycle / SWEEP_MS) ** 1.4)
}

function reducedStep(current: number, end: number): number {
  const open = Math.round(end * 0.183)
  const step = Math.round(end * 0.27)
  return current >= end ? open : Math.min(end, current + step)
}

function createPlayback(
  animate: ComputedRef<boolean>,
  clockPresses: Ref<number>,
  comparison: ComputedRef<DrawsComparison>,
  playing: Ref<boolean>
) {
  let rafId = 0
  let startAt = 0

  const stopPlay = () => {
    playing.value = false
    if (rafId) {
      cancelAnimationFrame(rafId)
      rafId = 0
    }
  }

  const tick = (now: number) => {
    if (!playing.value) {
      rafId = 0
      return
    }
    clockPresses.value = sweepPresses(now - startAt, comparison.value.end)
    rafId = requestAnimationFrame(tick)
  }

  const startPlay = (initialPhase = 0) => {
    if (!animate.value) {
      clockPresses.value = reducedStep(clockPresses.value, comparison.value.end)
      return
    }
    stopPlay()
    playing.value = true
    startAt = performance.now() - initialPhase * CYCLE_MS
    rafId = requestAnimationFrame(tick)
  }

  return { startPlay, stopPlay }
}

/**
 * Derives the slider's position, the squares each setting reached by the run's
 * end, and its squares across the rooms from the press clock and spotlit seed.
 */
function deckReadings(
  activeSeed: Ref<number | null>,
  clockPresses: Ref<number>,
  comparison: ComputedRef<DrawsComparison>
) {
  const sliderVal = computed(() => pressesToSlider(clockPresses.value, comparison.value.end))
  const endSquares = computed(() => {
    const k = activeSeed.value
    const data = comparison.value
    return k === null
      ? data.squareMedians
      : ([data.reaches[0][k]!.squares, data.reaches[1][k]!.squares] as const)
  })
  const roomTotals = computed(
    () =>
      [
        totalRoomSquaresAt(0, clockPresses.value, activeSeed.value, comparison.value),
        totalRoomSquaresAt(1, clockPresses.value, activeSeed.value, comparison.value)
      ] as const
  )
  return { endSquares, roomTotals, sliderVal }
}

/**
 * Plays the sweep once the deck mounts, and rests the clock on the run's end
 * under reduced motion.
 */
function followMotion(
  animate: ComputedRef<boolean>,
  clockPresses: Ref<number>,
  comparison: ComputedRef<DrawsComparison>,
  { startPlay, stopPlay }: ReturnType<typeof createPlayback>
) {
  watch(animate, (allowed) => {
    if (!allowed) {
      stopPlay()
      clockPresses.value = comparison.value.end
    }
  })
  onMounted(() => {
    if (animate.value) startPlay(0.15)
  })
  onBeforeUnmount(stopPlay)
}

/**
 * Reactive press-clock, seed-spotlight, and reduced-motion playback controller
 * for the `ResultsDraws` studio deck.
 */
export function useDrawsClock(comparison: ComputedRef<DrawsComparison>) {
  const animate = useMotion()
  const activeSeed = ref<number | null>(null)
  const clockPresses = ref(comparison.value.end)
  const playing = ref(false)
  const playback = createPlayback(animate, clockPresses, comparison, playing)
  const { startPlay, stopPlay } = playback

  const togglePlay = () => {
    if (playing.value) {
      stopPlay()
      return
    }
    const end = comparison.value.end
    const phase =
      clockPresses.value >= end
        ? 0
        : (pressesToSlider(clockPresses.value, end) / 1000) * (SWEEP_MS / CYCLE_MS)
    startPlay(phase)
  }

  const jumpClock = (presses: number) => {
    stopPlay()
    clockPresses.value = presses
  }
  const onScrub = (ev: Event) => {
    stopPlay()
    clockPresses.value = sliderToPresses(Number((ev.target as HTMLInputElement).value), comparison.value.end)
  }

  followMotion(animate, clockPresses, comparison, playback)

  return {
    ...deckReadings(activeSeed, clockPresses, comparison),
    activeSeed,
    clockPresses,
    jumpClock,
    onScrub,
    playing,
    togglePlay
  }
}
