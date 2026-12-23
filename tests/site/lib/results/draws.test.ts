// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  ALPHA,
  DEFAULT_DRAWS,
  EXAMPLE_DRAWS_INPUT,
  SETTINGS,
  buildComparison,
  gehanScore,
  medianOf,
  permutationP,
  pressesText,
  pressesToSlider,
  sliderToPresses,
  sooner
} from '../../../../docs/.vitepress/lib/results/draws.ts'
import {
  clearRoomGrayCache,
  loadRoomGray,
  paintRoomGrid
} from '../../../../docs/.vitepress/lib/results/draws-paint.ts'
import {
  ROOM_MAP,
  ROOM_MODELS,
  TILE_SIDE,
  TOTAL_FOUR_ROOM_TILES,
  roomCountAt,
  roomPctAt,
  roomReachAt,
  roomTileSeeds,
  tileReachedBySeed,
  totalRoomSquaresAt
} from '../../../../docs/.vitepress/lib/results/draws-rooms.ts'
import { Recorder } from '../../common/canvas.ts'

class GridRecorder extends Recorder {
  lineWidth = 1
  strokeStyle = ''
  strokes: { height: number; style: string; width: number; x: number; y: number }[] = []

  override clearRect(): void {
    super.clearRect()
    this.strokes = []
  }

  strokeRect(x: number, y: number, width: number, height: number): void {
    this.strokes.push({ height, style: this.strokeStyle, width, x, y })
  }
}

afterEach(() => {
  clearRoomGrayCache()
})

describe('draws ordering and formatting', () => {
  it('orders uncensored and censored press times cleanly', () => {
    expect([
      sooner(100, 200),
      sooner(200, 100),
      sooner(150, 150),
      sooner(100, null),
      sooner(null, 100),
      sooner(null, null)
    ]).toStrictEqual([1, -1, 0, 1, -1, 0])
  })

  it('computes Gehan scores, exact one-sided permutation p-values, and censored medians', () => {
    expect(gehanScore([10, 20], [30, 40])).toBe(4)
    expect(permutationP([10, 20], [30, 40])).toBeCloseTo(1 / 6, 6)
    expect(permutationP([30, 40], [10, 20])).toBe(1)
    expect(medianOf([null, null])).toBeNull()
    expect(medianOf([30, null, 10, 20])).toBe(20)
    expect(medianOf([40, 10, 20, 30])).toBe(20)
    expect(medianOf([null, 10])).toBe(10)
    expect(medianOf([null, 10, null])).toBeNull()
  })

  it('formats press counts and maps slider positions symmetrically', () => {
    expect([
      pressesText(null),
      pressesText(13_000),
      pressesText(800_000),
      pressesText(1_080_000),
      pressesText(1_200_000)
    ]).toStrictEqual(['–', '13K', '800K', '1.08M', '1.20M'])

    const end = 1_200_000
    expect([
      sliderToPresses(0, end),
      sliderToPresses(1000, end),
      pressesToSlider(0, end),
      pressesToSlider(end, end)
    ]).toStrictEqual([0, end, 0, 1000])

    const mid = sliderToPresses(500, end)
    expect(Math.abs(pressesToSlider(mid, end) - 500)).toBeLessThanOrEqual(1)
  })
})

describe('draws comparison builder', () => {
  it('builds the default five-seed comparison live from events.json with exact verdict stats', () => {
    expect(SETTINGS).toHaveLength(2)
    expect(DEFAULT_DRAWS.alpha).toBe(ALPHA)
    expect(DEFAULT_DRAWS.flags).toHaveLength(7)
    expect(DEFAULT_DRAWS.goal.event).toBe('EVENT_GOT_POKEDEX')
    expect(DEFAULT_DRAWS.kept).toBe(true)
    expect(DEFAULT_DRAWS.verdict).toStrictEqual({ chance: '100%', p: '0.004', word: 'KEEP THE DRAWS' })
    expect(DEFAULT_DRAWS.goal.medians).toStrictEqual([800_000, null])
    expect(DEFAULT_DRAWS.squareMedians).toStrictEqual([630, 402])
    expect(DEFAULT_DRAWS.squaresP).toBeCloseTo(1 / 252, 6)
    expect(DEFAULT_DRAWS.maxSeedSquares).toBe(701)
  })

  it('verdicts KEEP THE RESET when draws do not beat reset and falls back on unknown goal', () => {
    const flipped = buildComparison({
      ...EXAMPLE_DRAWS_INPUT,
      alpha: undefined,
      goal: 'UNKNOWN_EVENT',
      presses: {
        ...EXAMPLE_DRAWS_INPUT.presses,
        EVENT_GOT_POKEDEX: [
          [null, null, null, null, null],
          [600_000, 700_000, 800_000, 900_000, 1_000_000]
        ]
      }
    })

    expect(flipped.kept).toBe(false)
    expect(flipped.goal.event).toBe('EVENT_GOT_POKEDEX')
    expect(flipped.verdict.word).toBe('KEEP THE RESET')
  })
})

describe('draws comparison statistics', () => {
  it('keeps the reset where the draws win more pairs without reaching alpha', () => {
    const close = buildComparison({
      ...EXAMPLE_DRAWS_INPUT,
      presses: {
        ...EXAMPLE_DRAWS_INPUT.presses,
        EVENT_GOT_POKEDEX: [
          [100_000, 200_000, 300_000, 900_000, 1_000_000],
          [400_000, 500_000, 600_000, 700_000, 800_000]
        ]
      }
    })

    expect([close.goal.chance, close.kept]).toStrictEqual([0.6, false])
  })

  it('counts a tied pair as half and reads the squares p-value one-sided over overlapping seeds', () => {
    const tied = buildComparison({
      ...EXAMPLE_DRAWS_INPUT,
      presses: {
        ...EXAMPLE_DRAWS_INPUT.presses,
        EVENT_GOT_POKEDEX: [
          [null, null, null, null, null],
          [null, null, null, null, null]
        ]
      },
      reached: [
        [400, 500, 600, 700, 800],
        [450, 550, 650, 750, 850]
      ]
    })

    expect(tied.goal.chance).toBe(0.5)
    expect(tied.squaresP).toBeCloseTo(183 / 252, 6)
  })
})

describe('draws room topology', () => {
  it('builds all four opening rooms and computes monotonic coverage across presses and seeds', () => {
    expect(ROOM_MODELS.map((r) => r.key)).toStrictEqual(['pallet', 'lab', 'house', 'bedroom'])
    expect(TOTAL_FOUR_ROOM_TILES).toBe(ROOM_MODELS.reduce((sum, r) => sum + r.total, 0))

    const pallet = ROOM_MAP.pallet
    const lab = ROOM_MAP.lab
    expect(roomReachAt(pallet, 0, 0, 0, DEFAULT_DRAWS)).toBe(0)
    expect(tileReachedBySeed(pallet, pallet.tiles[0]!, 0, 0, 0, DEFAULT_DRAWS)).toBe(false)
    expect(roomCountAt(pallet, 0, 0, null, DEFAULT_DRAWS)).toBe(0)
    expect(roomCountAt(pallet, 0, DEFAULT_DRAWS.end, null, DEFAULT_DRAWS)).toBeGreaterThan(
      roomCountAt(pallet, 1, DEFAULT_DRAWS.end, null, DEFAULT_DRAWS)
    )
    expect(roomPctAt(pallet, 0, DEFAULT_DRAWS.end, null, DEFAULT_DRAWS)).toBeGreaterThan(
      roomPctAt(pallet, 1, DEFAULT_DRAWS.end, null, DEFAULT_DRAWS)
    )
    expect(roomCountAt(lab, 0, DEFAULT_DRAWS.end, 0, DEFAULT_DRAWS)).toBeGreaterThan(0)
    expect(roomTileSeeds(lab, lab.tiles[0]!, 0, DEFAULT_DRAWS.end, 0, DEFAULT_DRAWS)).toBe(5)
    expect(roomTileSeeds(lab, lab.tiles[0]!, 0, 0, 0, DEFAULT_DRAWS)).toBe(0)
    expect(
      DEFAULT_DRAWS.seeds.map((_, k) => roomCountAt(lab, 0, DEFAULT_DRAWS.end, k, DEFAULT_DRAWS))
    ).toStrictEqual([71, 76, 68, 75, 79])
    expect(totalRoomSquaresAt(0, DEFAULT_DRAWS.end, null, DEFAULT_DRAWS)).toBeGreaterThan(
      totalRoomSquaresAt(1, DEFAULT_DRAWS.end, null, DEFAULT_DRAWS)
    )
  })

  it('fills each room to its own share in the input, draws apart from reset', () => {
    const all = [1, 1, 1, 1, 1]
    const none = [0, 0, 0, 0, 0]
    const comparison = buildComparison({
      ...EXAMPLE_DRAWS_INPUT,
      rooms: { bedroom: [all, none], house: [none, all], lab: [all, none] }
    })
    const counts = [ROOM_MAP.lab, ROOM_MAP.house, ROOM_MAP.bedroom].map((room) =>
      ([0, 1] as const).map((setting) => roomCountAt(room, setting, comparison.end, null, comparison))
    )

    expect(counts).toStrictEqual([
      [ROOM_MAP.lab.total, 0],
      [0, ROOM_MAP.house.total],
      [ROOM_MAP.bedroom.total, 0]
    ])
  })
})

describe('draws room canvas cache', () => {
  it('caches grayscale room canvases, handles decode rejection, and handles null context', async () => {
    const recorder = new GridRecorder()
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(recorder as never)
    vi.spyOn(HTMLImageElement.prototype, 'decode').mockResolvedValue()

    const first = await loadRoomGray('bedroom', 'light')
    const cached = await loadRoomGray('bedroom', 'light')
    expect(cached).toBe(first)
    expect(recorder.views.length).toBeGreaterThan(0)

    vi.spyOn(HTMLImageElement.prototype, 'decode').mockRejectedValue(new Error('decode failed'))
    const dark = await loadRoomGray('bedroom', 'dark')
    expect(dark.width).toBe(ROOM_MAP.bedroom.w * TILE_SIDE)

    clearRoomGrayCache()
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
    const empty = await loadRoomGray('house', 'light')
    expect(empty.height).toBe(ROOM_MAP.house.h * TILE_SIDE)
  })
})

describe('draws room painting', () => {
  it('paints draws, reset, and wipe modes in light and dark schemes with live frontier', () => {
    const recorder = new GridRecorder()
    const base = document.createElement('canvas')
    const canvas = document.createElement('canvas')
    canvas.width = ROOM_MAP.bedroom.w * TILE_SIDE
    canvas.height = ROOM_MAP.bedroom.h * TILE_SIDE

    vi.spyOn(canvas, 'getContext').mockReturnValueOnce(null)
    paintRoomGrid({
      base,
      canvas,
      comparison: DEFAULT_DRAWS,
      liveFrontier: false,
      mode: 'draws',
      presses: DEFAULT_DRAWS.end,
      room: ROOM_MAP.bedroom,
      scheme: 'light',
      seed: null,
      splitPct: 50
    })
    expect(recorder.marks).toHaveLength(0)

    vi.spyOn(canvas, 'getContext').mockReturnValue(recorder as never)
    for (const [mode, scheme, presses, liveFrontier] of [
      ['draws', 'light', 250_000, true],
      ['reset', 'dark', 250_000, true],
      ['wipe', 'light', DEFAULT_DRAWS.end, false]
    ] as const) {
      paintRoomGrid({
        base,
        canvas,
        comparison: DEFAULT_DRAWS,
        liveFrontier,
        mode,
        presses,
        room: ROOM_MAP.bedroom,
        scheme,
        seed: null,
        splitPct: 50
      })
      expect(recorder.marks.length).toBeGreaterThan(0)
      expect(recorder.strokes.length).toBeGreaterThan(ROOM_MAP.bedroom.total)
    }
  })
})
