import { spriteMark } from '../../../lib/game/actors.ts'
import { type FlagComparison, pressesText } from '../../../lib/results/draws.ts'
import { IconCaret } from './draws-canvas.tsx'
import { type DeckState, drawDualBar } from './draws-stage.tsx'

function drawFlagLabel(event: string, short: string) {
  if (event === 'EVENT_GOT_POKEDEX') {
    return (
      <>
        POK<span class="results-draws-ecute">é</span>DEX
      </>
    )
  }
  return short
}

function drawSeedCard(
  label: string,
  ds: number,
  rs: number,
  maxSq: number,
  active: boolean,
  onClick: () => void
) {
  return (
    <button
      aria-current={active ? 'true' : undefined}
      aria-pressed={active}
      class={['results-draws-seed focus-ring', active ? 'results-draws-seed-on' : '']}
      onClick={onClick}
      type="button"
    >
      <span class="results-draws-seed-id">
        {active ? <IconCaret /> : null}
        <span>{label}</span>
      </span>
      <span class="results-draws-seed-sq">
        <span class="text-denim-text">{ds}</span>
        <span class="text-quiet">/</span>
        <span class="results-draws-heath">{rs}</span>
      </span>
      {drawDualBar(Math.round((ds / maxSq) * 100), Math.round((rs / maxSq) * 100))}
    </button>
  )
}

/**
 * Draws the median and five-seed all-map square count cards.
 */
export function drawSeedsBox(state: DeckState, onSeed: (seed: number | null) => void) {
  const { activeSeed: k, comparison: data } = state
  const count = data.seeds.length
  return (
    <section aria-label={`All-map squares reached by seed 1 to ${count}`} class="results-draws-seeds-box">
      <div class="results-draws-subhead">
        <span class="results-draws-cap text-quiet">SEEDS 1–{count} · ALL-MAP SQUARES</span>
        <span class="results-draws-cap text-quiet">P {data.squaresP.toFixed(3)}</span>
      </div>
      <div aria-label="Spotlight one seed across rooms and flags" class="results-draws-seeds" role="group">
        {drawSeedCard(
          'MED',
          data.squareMedians[0],
          data.squareMedians[1],
          data.maxSeedSquares,
          k === null,
          () => onSeed(null)
        )}
        {data.seeds.map((n, si) =>
          drawSeedCard(
            `S${n}`,
            data.reaches[0][si]!.squares,
            data.reaches[1][si]!.squares,
            data.maxSeedSquares,
            k === si,
            () => onSeed(k === si ? null : si)
          )
        )}
      </div>
    </section>
  )
}

function drawFlagTrack(dPos: number, rPos: number, curPos: number, dUnset: boolean, rUnset: boolean) {
  return (
    <span aria-hidden="true" class="results-draws-f-track">
      <span class="results-draws-f-axis" />
      <span class="results-draws-f-cursor" style={{ left: `${curPos}%` }} />
      <span
        class="results-draws-f-span"
        style={{ left: `${Math.min(dPos, rPos)}%`, width: `${Math.max(1.5, Math.abs(rPos - dPos))}%` }}
      />
      <span
        class={['results-draws-f-dot', dUnset ? 'results-draws-f-unset text-denim-mark' : 'bg-denim-mark']}
        style={{ left: `${dPos}%` }}
      />
      <span
        class={['results-draws-f-dot', rUnset ? 'results-draws-f-unset text-heath-mark' : 'bg-heath-mark']}
        style={{ left: `${rPos}%` }}
      />
    </span>
  )
}

function drawFlagRow(item: FlagComparison, state: DeckState, jumpClock: (presses: number) => void) {
  const { activeSeed: k, clockPresses, comparison: data } = state
  const isGoal = item.event === data.goal.event
  const dVal = k === null ? item.medians[0] : item.presses[0][k]!
  const rVal = k === null ? item.medians[1] : item.presses[1][k]!
  const target = dVal ?? data.end
  const active = Math.abs(clockPresses - target) < 18_000
  const dPos = dVal === null ? 98 : Math.min(98, Math.max(2, (dVal / data.end) * 100))
  const rPos = rVal === null ? 98 : Math.min(98, Math.max(2, (rVal / data.end) * 100))
  const curPos = Math.min(98, Math.max(2, (clockPresses / data.end) * 100))
  const n = data.seeds.length
  return (
    <button
      aria-pressed={active}
      class={[
        'results-draws-flag focus-ring',
        isGoal ? 'results-draws-goal' : '',
        active ? 'results-draws-picked' : ''
      ]}
      onClick={() => jumpClock(target)}
      type="button"
    >
      <span class="results-draws-f-name">
        <span aria-hidden="true" class="results-draws-sprite" innerHTML={spriteMark(item.sprite)} />
        <span class="results-draws-cap-strong text-ink">{drawFlagLabel(item.event, item.short)}</span>
      </span>
      {drawFlagTrack(dPos, rPos, curPos, dVal === null, rVal === null)}
      <span class="results-draws-f-nums">
        <span class="text-denim-text">{dVal === null ? 'UNSET' : pressesText(dVal)}</span>
        <span class="text-quiet">/</span>
        <span class="results-draws-heath">{rVal === null ? 'UNSET' : pressesText(rVal)}</span>
      </span>
      <span class="results-draws-f-stat text-quiet">
        <span>
          {item.set[0]}/{n}·{item.set[1]}/{n}
        </span>
        <span class="text-ink">P {item.p.toFixed(3)}</span>
      </span>
    </button>
  )
}

/**
 * Draws the seven-flag dumbbell arrival-track ledger.
 */
export function drawFlagsBox(state: DeckState, jumpClock: (presses: number) => void) {
  const { comparison: data } = state
  const endLabel = pressesText(data.end)
  return (
    <section
      aria-label={`Presses to each milestone flag on a 0 to ${endLabel} scale`}
      class="results-draws-flags-box"
    >
      <div class="results-draws-subhead">
        <span class="results-draws-cap text-quiet">
          {data.flags.length} FLAGS · 0 TO {endLabel} PRESSES
        </span>
      </div>
      <div aria-label="Snap press clock to milestone flag" class="results-draws-flags" role="group">
        {data.flags.map((item) => drawFlagRow(item, state, jumpClock))}
      </div>
    </section>
  )
}
