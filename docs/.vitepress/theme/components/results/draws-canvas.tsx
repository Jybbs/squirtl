import { type PropType, defineComponent, onMounted, ref, watch } from 'vue'

import type { DrawsComparison }                from '../../../lib/results/draws.ts'
import {
  type GridPaintMode,
  loadRoomGray,
  paintRoomGrid
} from '../../../lib/results/draws-paint.ts'
import { type RoomModel, TILE_SIDE }           from '../../../lib/results/draws-rooms.ts'

/**
 * Pixelated Game Boy room canvas component rendering Draws, Reset, or 50/50
 * split-wipe exploration coverage for one room.
 */
export const RoomGridCanvas = defineComponent({
  name  : 'RoomGridCanvas',
  props : {
    ariaLabel    : { required: true, type: String },
    canvasClass  : { default: 'results-draws-canvas', type: String },
    comparison   : { required: true, type: Object as PropType<DrawsComparison> },
    liveFrontier : { default: false, type: Boolean },
    mode         : { required: true, type: String as PropType<GridPaintMode> },
    presses      : { required: true, type: Number },
    room         : { required: true, type: Object as PropType<RoomModel> },
    scheme       : { required: true, type: String as PropType<'dark' | 'light'> },
    seed         : { default: null, type: Number as PropType<number | null> },
    splitPct     : { default: 50, type: Number }
  },
  setup: props => {
    const el = ref<HTMLCanvasElement>()
    let base: HTMLCanvasElement | null = null

    const repaint = () => {
      if (!el.value || !base) return
      paintRoomGrid({
        base,
        canvas       : el.value,
        comparison   : props.comparison,
        liveFrontier : props.liveFrontier,
        mode         : props.mode,
        presses      : props.presses,
        room         : props.room,
        scheme       : props.scheme,
        seed         : props.seed,
        splitPct     : props.splitPct
      })
    }

    const load = async () => {
      base = await loadRoomGray(props.room.key, props.scheme)
      repaint()
    }

    onMounted(() => { void load() })
    watch(() => [props.room.key, props.scheme] as const, () => { void load() })
    watch(
      () => [
        props.presses, props.seed, props.mode, props.splitPct, props.liveFrontier, props.comparison
      ] as const,
      repaint
    )

    return () => (
      <canvas
        aria-label={props.ariaLabel}
        class={['pixelated', props.canvasClass]}
        height={props.room.h * TILE_SIDE}
        ref={el}
        role="img"
        width={props.room.w * TILE_SIDE}
      />
    )
  }
})

/**
 * Inline play icon avoiding Unicode glyph fallback in JetBrains Mono.
 */
export const IconPlay = () => (
  <svg aria-hidden="true" class="results-draws-ico" height="9" viewBox="0 0 10 10" width="9">
    <polygon fill="currentColor" points="2,1 9,5 2,9" />
  </svg>
)

/**
 * Inline pause icon avoiding Unicode glyph fallback in JetBrains Mono.
 */
export const IconPause = () => (
  <svg aria-hidden="true" class="results-draws-ico" height="9" viewBox="0 0 10 10" width="9">
    <rect fill="currentColor" height="8" width="2.5" x="1.5" y="1" />
    <rect fill="currentColor" height="8" width="2.5" x="6" y="1" />
  </svg>
)

/**
 * Inline active-seed caret avoiding Unicode glyph fallback in JetBrains Mono.
 */
export const IconCaret = () => (
  <svg aria-hidden="true" class="results-draws-ico" height="9" viewBox="0 0 8 10" width="7">
    <polygon fill="currentColor" points="1,1.5 7,5 1,8.5" />
  </svg>
)
