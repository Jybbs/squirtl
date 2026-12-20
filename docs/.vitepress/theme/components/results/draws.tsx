import { useData }                                     from 'vitepress'
import { type PropType, computed, defineComponent, ref } from 'vue'

import type { Place }                            from '../../../lib/game/rooms.ts'
import { DEFAULT_DRAWS, type DrawsComparison }   from '../../../lib/results/draws.ts'
import { useDrawsClock }                         from '../../../lib/results/draws-clock.ts'
import { ROOM_MAP }                              from '../../../lib/results/draws-rooms.ts'
import { drawFlagsBox, drawSeedsBox } from './draws-ledger.tsx'
import {
  type DeckState,
  drawHeader,
  drawRoomStage,
  drawRoomStrip
} from './draws-stage.tsx'

/**
 * Compact studio deck comparing Draws by rarity against Reset onto the winner:
 * four live split-wipe room switchers over a paired Draws-vs-Reset room stage,
 * paired with five-seed all-map square cards and a seven-flag dumbbell arrival
 * ledger synchronized to an interactive press clock.
 */
export const ResultsDraws = defineComponent({
  name  : 'ResultsDraws',
  props : {
    comparison: { default: () => DEFAULT_DRAWS, type: Object as PropType<DrawsComparison> }
  },
  setup: props => {
    const { isDark } = useData()
    const dataRef    = computed(() => props.comparison)
    const activeRoom = ref<Place>('pallet')
    const clock      = useDrawsClock(dataRef)

    return () => {
      const state: DeckState = {
        activeRoom   : activeRoom.value,
        activeSeed   : clock.activeSeed.value,
        clockPresses : clock.clockPresses.value,
        comparison   : dataRef.value,
        endSquares   : clock.endSquares.value,
        playing      : clock.playing.value,
        roomTotals   : clock.roomTotals.value,
        scheme       : isDark.value ? 'dark' : 'light',
        sliderVal    : clock.sliderVal.value
      }
      const room = ROOM_MAP[state.activeRoom]

      return (
        <div class="results-draws @container">
          {drawHeader(state, clock.togglePlay, clock.onScrub)}
          <div class="results-draws-deck">
            <div class="results-draws-stage-col">
              {drawRoomStrip(state, key => { activeRoom.value = key })}
              {drawRoomStage(room, state)}
            </div>
            <aside
              aria-label="Per-seed square counts and milestone press arrival tracks"
              class="results-draws-data-col"
            >
              {drawSeedsBox(state, seed => { clock.activeSeed.value = seed })}
              {drawFlagsBox(state, clock.jumpClock)}
            </aside>
          </div>
        </div>
      )
    }
  }
})
