import WORLD                            from '../art/world.json' with { type: 'json' }
import { packedAt, shadesOf }           from '../game/palettes.ts'
import type { Place }                   from '../game/rooms.ts'
import { hexOf, hueHex, mixRgb, rgbOf } from '../identity/identity.ts'
import type { DrawsComparison }         from './draws.ts'
import {
  type RoomModel,
  type RoomTile,
  TILE_SIDE,
  roomTileSeeds
} from './draws-rooms.ts'

export type GridPaintMode = 'draws' | 'reset' | 'wipe'

export interface PaintGridOptions {
  base         : HTMLCanvasElement
  canvas       : HTMLCanvasElement
  comparison   : DrawsComparison
  liveFrontier : boolean
  mode         : GridPaintMode
  presses      : number
  room         : RoomModel
  scheme       : 'dark' | 'light'
  seed         : number | null
  splitPct     : number
}

interface PaintColors {
  denim     : string
  denimEdge : string
  gridLine  : string
  heath     : string
  heathEdge : string
  inkHex    : string
}

const GRAYS: Readonly<Record<'dark' | 'light', readonly [string, string]>> = {
  dark  : [hexOf('dark'), hexOf('muted')],
  light : [hexOf('ground'), hexOf('quiet')]
}

const seedAlpha = (seeds: number) => 0.24 + 0.145 * seeds

const rgbHex = (rgb: readonly number[]) =>
  `#${rgb.map(v => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0')).join('')}`

const baseCache = new Map<string, Promise<HTMLCanvasElement>>()

/**
 * Clears cached grayscale room canvases, intended for isolated test runs.
 */
export function clearRoomGrayCache(): void {
  baseCache.clear()
}

async function decodeRoomGray(room: Place, scheme: 'dark' | 'light'): Promise<HTMLCanvasElement> {
  const entry = WORLD[room]
  const rw    = Number(entry.w)
  const rh    = Number(entry.h)
  const rpad  = Number(entry.pad)
  const off   = document.createElement('canvas')
  off.width   = rw * TILE_SIDE
  off.height  = rh * TILE_SIDE
  const ctx   = off.getContext('2d')
  if (!ctx) return off

  const image = new Image()
  image.src   = entry.image.light
  try {
    await image.decode()
  } catch {
    return off
  }

  ctx.imageSmoothingEnabled = false
  ctx.clearRect(0, 0, off.width, off.height)
  ctx.drawImage(
    image,
    rpad * TILE_SIDE,
    rpad * TILE_SIDE,
    rw * TILE_SIDE,
    rh * TILE_SIDE,
    0,
    0,
    rw * TILE_SIDE,
    rh * TILE_SIDE
  )
  const drawn      = ctx.getImageData(0, 0, rw * TILE_SIDE, rh * TILE_SIDE)
  const shades     = shadesOf(drawn.data)
  const [from, to] = GRAYS[scheme].map(hex => rgbOf(hex))
  const steps      = shades.map((_, k) => mixRgb(from!, to!, k / Math.max(1, shades.length - 1)))
  for (let at = 0; at < drawn.data.length; at += 4) {
    const step         = steps[Math.max(0, shades.indexOf(packedAt(drawn.data, at)))]!
    drawn.data[at]     = step[0]!
    drawn.data[at + 1] = step[1]!
    drawn.data[at + 2] = step[2]!
  }
  ctx.putImageData(drawn, 0, 0)
  return off
}

/**
 * Loads and caches a scheme-matched grayscale base canvas for `room`.
 */
export function loadRoomGray(room: Place, scheme: 'dark' | 'light'): Promise<HTMLCanvasElement> {
  const key = `${room}:${scheme}`
  const hit = baseCache.get(key)
  if (hit) return hit
  const pending = decodeRoomGray(room, scheme)
  baseCache.set(key, pending)
  return pending
}

function colorsFor(scheme: 'dark' | 'light'): PaintColors {
  const isDark   = scheme === 'dark'
  const denim    = hueHex('denim')
  const heath    = hueHex('heath')
  const denimRgb = rgbOf(denim)
  const heathRgb = rgbOf(heath)
  return {
    denim,
    denimEdge : rgbHex(mixRgb(denimRgb, isDark ? [255, 255, 255] : [18, 36, 68], isDark ? 0.42 : 0.22)),
    gridLine  : isDark ? 'rgba(255,255,255,0.11)' : 'rgba(20,25,36,0.12)',
    heath,
    heathEdge : rgbHex(mixRgb(heathRgb, isDark ? [255, 255, 255] : [68, 20, 38], isDark ? 0.35 : 0.2)),
    inkHex    : isDark ? hexOf('ground') : hexOf('night')
  }
}

function paintTile(
  ctx         : CanvasRenderingContext2D,
  tile        : RoomTile,
  colors      : PaintColors,
  opts        : PaintGridOptions,
  splitPx     : number,
  prevPresses : number
): void {
  const px = tile.x * TILE_SIDE
  const py = tile.y * TILE_SIDE
  const side: 'draws' | 'reset' = opts.mode === 'wipe'
    ? (px + TILE_SIDE / 2 < splitPx ? 'draws' : 'reset')
    : opts.mode

  ctx.strokeStyle = colors.gridLine
  ctx.lineWidth   = 1
  ctx.strokeRect(px + 0.5, py + 0.5, TILE_SIDE - 1, TILE_SIDE - 1)

  const setting: 0 | 1 = side === 'draws' ? 0 : 1
  const hits = roomTileSeeds(opts.room, tile, setting, opts.presses, opts.seed, opts.comparison)
  if (hits === 0) return

  const isFresh = opts.liveFrontier
    && opts.presses < opts.comparison.end
    && roomTileSeeds(opts.room, tile, setting, prevPresses, opts.seed, opts.comparison) === 0
  const cap  = side === 'draws' ? 0.95 : 0.92
  const high = side === 'draws' ? 0.72 : 0.68
  const low  = side === 'draws' ? 0.42 : 0.38

  ctx.fillStyle   = side === 'draws' ? colors.denim : colors.heath
  ctx.globalAlpha = isFresh ? Math.min(cap, seedAlpha(hits) + 0.14) : seedAlpha(hits)
  ctx.fillRect(px + 1, py + 1, TILE_SIDE - 2, TILE_SIDE - 2)

  ctx.globalAlpha = isFresh ? 0.95 : (hits >= 4 ? high : low)
  ctx.strokeStyle = isFresh ? colors.inkHex : (side === 'draws' ? colors.denimEdge : colors.heathEdge)
  ctx.lineWidth   = 1
  ctx.strokeRect(px + 1.5, py + 1.5, TILE_SIDE - 3, TILE_SIDE - 3)
  ctx.globalAlpha = 1
}

/**
 * Paints a pixelated Game Boy room color-filling grid onto `canvas`.
 */
export function paintRoomGrid(opts: PaintGridOptions): void {
  const ctx = opts.canvas.getContext('2d')
  if (!ctx) return

  const colors      = colorsFor(opts.scheme)
  const splitPx     = Math.round((opts.splitPct / 100) * opts.room.w * TILE_SIDE)
  const prevPresses = opts.liveFrontier && opts.presses > 0 && opts.presses < opts.comparison.end
    ? Math.max(0, opts.presses - 75_000)
    : opts.presses

  ctx.imageSmoothingEnabled = false
  ctx.clearRect(0, 0, opts.canvas.width, opts.canvas.height)
  ctx.drawImage(opts.base, 0, 0)

  for (const tile of opts.room.tiles) paintTile(ctx, tile, colors, opts, splitPx, prevPresses)

  if (opts.mode === 'reset' || (opts.mode === 'wipe' && opts.room.anchor[0] * TILE_SIDE >= splitPx)) {
    const [ax, ay]  = opts.room.anchor
    ctx.strokeStyle = colors.heathEdge
    ctx.lineWidth   = 2
    ctx.strokeRect(ax * TILE_SIDE + 1, ay * TILE_SIDE + 1, TILE_SIDE - 2, TILE_SIDE - 2)
  }
}
