import type { Place }                     from '../../../lib/game/rooms.ts'
import { type DrawsComparison, pressesText } from '../../../lib/results/draws.ts'
import {
  ROOM_MODELS,
  type RoomModel,
  TOTAL_FOUR_ROOM_TILES,
  roomCountAt,
  roomPctAt
}                                            from '../../../lib/results/draws-rooms.ts'
import { Chip }                              from '../kit/chip.tsx'
import { IconPause, IconPlay, RoomGridCanvas } from './draws-canvas.tsx'

/**
 * Shared render state passed to each section builder of `ResultsDraws`.
 */
export interface DeckState {
  activeRoom   : Place
  activeSeed   : number | null
  clockPresses : number
  comparison   : DrawsComparison
  endSquares   : readonly [number, number]
  playing      : boolean
  roomTotals   : readonly [number, number]
  scheme       : 'dark' | 'light'
  sliderVal    : number
}

/**
 * Draws a paired Denim-over-Heath dual progress bar.
 */
export function drawDualBar(drawsPct: number, resetPct: number) {
  return (
    <span aria-hidden="true" class="results-draws-dual-bar">
      <span class="results-draws-track">
        <span class="results-draws-fill bg-denim-mark" style={{ width: `${drawsPct}%` }} />
      </span>
      <span class="results-draws-track">
        <span class="results-draws-fill bg-heath-mark" style={{ width: `${resetPct}%` }} />
      </span>
    </span>
  )
}

function drawKpis(state: DeckState) {
  const { activeSeed: k, comparison: data, endSquares } = state
  const [dEnd, rEnd] = endSquares
  return (
    <dl aria-label="Comparison verdict statistics" class="results-draws-kpis">
      <div class="results-draws-kpi">
        <dt class="results-draws-cap text-quiet">
          POK<span class="results-draws-ecute">é</span>DEX SOONER
        </dt>
        <dd class="results-draws-num text-denim-text">{data.verdict.chance}</dd>
      </div>
      <div class="results-draws-kpi">
        <dt class="results-draws-cap text-quiet">EXACT P</dt>
        <dd class="results-draws-num text-ink">{data.verdict.p}</dd>
      </div>
      <div class="results-draws-kpi">
        <dt class="results-draws-cap text-quiet">
          {k === null ? 'MEDIAN SQ' : `S${data.seeds[k]} SQ`}
        </dt>
        <dd class="results-draws-num">
          <span class="text-denim-text">{dEnd}</span>
          <span class="text-quiet">/</span>
          <span class="results-draws-heath">{rEnd}</span>
        </dd>
      </div>
    </dl>
  )
}

/**
 * Draws the slim studio header with verdict chips, inline KPIs, and press clock.
 */
export function drawHeader(
  state      : DeckState,
  togglePlay : () => void,
  onScrub    : (ev: Event) => void
) {
  const { clockPresses, comparison: data, playing, sliderVal } = state
  const endLabel = pressesText(data.end)
  return (
    <header class="results-draws-bar">
      <div class="results-draws-bar-lead">
        <div class="results-draws-chips">
          <Chip hue="denim" name={data.verdict.word} />
          <Chip hue="heath" name="VS RESET ONTO WINNER" quiet />
        </div>
        {drawKpis(state)}
      </div>
      <div class="results-draws-clock">
        <button
          aria-pressed={playing}
          class="results-draws-play focus-ring"
          onClick={togglePlay}
          type="button"
        >
          {playing ? <IconPause /> : <IconPlay />}
          <span>{playing ? 'PAUSE' : 'REPLAY'}</span>
        </button>
        <input
          aria-label={`Press clock from 0 to ${endLabel} presses`}
          class="results-draws-range focus-ring"
          max="1000"
          min="0"
          onInput={onScrub}
          type="range"
          value={sliderVal}
        />
        <span aria-live="polite" class="results-draws-readout text-ink">
          {clockPresses === 0 ? '0' : pressesText(clockPresses)}
        </span>
      </div>
    </header>
  )
}

function drawRoomTab(rm: RoomModel, state: DeckState, onSelect: (key: Place) => void) {
  const { activeRoom, activeSeed: k, clockPresses, comparison: data, scheme } = state
  const selected = activeRoom === rm.key
  const dSq      = roomCountAt(rm, 0, clockPresses, k, data)
  const rSq      = roomCountAt(rm, 1, clockPresses, k, data)
  const dPct     = roomPctAt(rm, 0, clockPresses, k, data)
  const rPct     = roomPctAt(rm, 1, clockPresses, k, data)
  return (
    <button
      aria-current={selected ? 'true' : undefined}
      aria-pressed={selected}
      class={['results-draws-room-tab focus-ring', selected ? 'results-draws-room-active' : '']}
      onClick={() => onSelect(rm.key)}
      type="button"
    >
      <span class="results-draws-tab-thumb">
        <RoomGridCanvas
          ariaLabel={`${rm.label} overview: Draws ${dPct}% left versus Reset ${rPct}% right`}
          canvasClass="results-draws-thumb-canvas"
          comparison={data}
          liveFrontier={false}
          mode="wipe"
          presses={clockPresses}
          room={rm}
          scheme={scheme}
          seed={k}
          splitPct={50}
        />
        <span aria-hidden="true" class="results-draws-thumb-split" />
      </span>
      <span class="results-draws-tab-meta">
        <span class="results-draws-cap-strong results-draws-tab-name text-ink">{rm.name}</span>
        <span class="results-draws-cap text-denim-text">+{dSq - rSq} SQ</span>
        {drawDualBar(dPct, rPct)}
      </span>
    </button>
  )
}

/**
 * Draws the live four-room split-wipe switcher strip.
 */
export function drawRoomStrip(state: DeckState, onSelect: (key: Place) => void) {
  return (
    <div aria-label="Select room to inspect side-by-side" class="results-draws-room-strip" role="group">
      {ROOM_MODELS.map(rm => drawRoomTab(rm, state, onSelect))}
    </div>
  )
}

function drawStageHalf(
  room  : RoomModel,
  mode  : 'draws' | 'reset',
  count : number,
  pct   : number,
  state : DeckState
) {
  const isDraws = mode === 'draws'
  const label   = isDraws
    ? `${room.label} under Draws by rarity: ${count} of ${room.total} squares (${pct}%)`
    : `${room.label} under Reset onto winner: ${count} of ${room.total} squares (${pct}%)`
  return (
    <div class="results-draws-half">
      <div class="results-draws-half-bar">
        <span class={['results-draws-cap-strong', isDraws ? 'text-denim-text' : 'results-draws-heath']}>
          {isDraws ? 'DRAWS' : 'RESET'}
        </span>
        <span class="results-draws-cap text-ink">{count}/{room.total} ({pct}%)</span>
      </div>
      <div
        class={['results-draws-canvas-box', isDraws && state.playing ? 'results-draws-live' : '']}
        style={{ aspectRatio: `${room.w} / ${room.h}` }}
      >
        <RoomGridCanvas
          ariaLabel={label}
          canvasClass="results-draws-canvas"
          comparison={state.comparison}
          liveFrontier={state.playing}
          mode={mode}
          presses={state.clockPresses}
          room={room}
          scheme={state.scheme}
          seed={state.activeSeed}
        />
      </div>
    </div>
  )
}

/**
 * Draws the focused paired Draws-vs-Reset canvas stage for the active room.
 */
export function drawRoomStage(room: RoomModel, state: DeckState) {
  const { activeSeed: k, clockPresses, comparison: data, roomTotals } = state
  const [dRoomTot, rRoomTot] = roomTotals
  const rD    = roomCountAt(room, 0, clockPresses, k, data)
  const rR    = roomCountAt(room, 1, clockPresses, k, data)
  const rDPct = roomPctAt(room, 0, clockPresses, k, data)
  const rRPct = roomPctAt(room, 1, clockPresses, k, data)
  return (
    <section aria-label={`${room.label} side-by-side Draws vs Reset stage`} class="results-draws-hero">
      <div class="results-draws-hero-head">
        <div class="results-draws-hero-title">
          <h2 class="results-draws-room-heading results-draws-cap-strong text-ink">{room.name}</h2>
          <span class="results-draws-cap text-quiet">
            {room.total} SQ · ALL 4 ROOMS {dRoomTot}/{rRoomTot} OF {TOTAL_FOUR_ROOM_TILES}
          </span>
        </div>
        <span class="results-draws-badge text-denim-text">
          +{rD - rR} SQ · {rDPct}% VS {rRPct}%
        </span>
      </div>
      <div class="results-draws-pair">
        {drawStageHalf(room, 'draws', rD, rDPct, state)}
        {drawStageHalf(room, 'reset', rR, rRPct, state)}
      </div>
    </section>
  )
}
