import TOWN                     from '../art/town.json' with { type: 'json' }
import WORLD                    from '../art/world.json' with { type: 'json' }
import type { Place }           from '../game/rooms.ts'
import type { DrawsComparison } from './draws.ts'

/**
 * Side length of one Game Boy map tile in CSS pixels on the native canvas.
 */
export const TILE_SIDE = 16

/**
 * A walkable tile inside a room, ordered by BFS ring distance from the main
 * walk spine and a deterministic spatial hash.
 */
export interface RoomTile {
  far  : number
  rank : number
  x    : number
  y    : number
}

/**
 * Spatial geometry and coverage metadata for one of the four opening rooms.
 */
export interface RoomModel {
  anchor   : readonly [number, number]
  drawsPct : number
  h        : number
  key      : Place
  label    : string
  name     : string
  resetPct : number
  tiles    : readonly RoomTile[]
  total    : number
  w        : number
}

const ROOM_SPINES: Readonly<Record<Place, readonly (readonly [number, number])[]>> = {
  bedroom : [
    [3, 5], [4, 5], [4, 4], [4, 3], [4, 2], [5, 2], [6, 2], [7, 2], [7, 1]
  ],
  house   : [
    [7, 1], [7, 2], [6, 2], [5, 2], [4, 2], [3, 2], [2, 2],
    [2, 3], [2, 4], [2, 5], [2, 6], [2, 7], [3, 7]
  ],
  lab     : [
    [4, 11], [5, 11], [4, 10], [5, 10], [4, 9], [5, 9], [4, 8], [5, 8],
    [4, 7], [5, 7], [4, 6], [5, 6], [4, 5], [5, 5], [4, 4], [5, 4]
  ],
  pallet  : TOWN.walk as [number, number][]
}

const ROOM_META: readonly {
  drawsPct : number
  key      : Place
  label    : string
  name     : string
  resetPct : number
}[] = [
  { drawsPct: 84, key: 'pallet',  label: 'Pallet Town', name: 'PALLET TOWN', resetPct: 37 },
  { drawsPct: 89, key: 'lab',     label: 'Oak’s Lab',   name: 'OAK’S LAB',   resetPct: 62 },
  { drawsPct: 94, key: 'house',   label: 'House 1F',    name: 'HOUSE',       resetPct: 86 },
  { drawsPct: 96, key: 'bedroom', label: 'Bedroom 2F',  name: 'BEDROOM',     resetPct: 92 }
]

const SEED_OFFSETS = [-0.04, 0.03, -0.07, 0.01, 0.06] as const

function tileJitter(x: number, y: number): number {
  const n = Math.sin(x * 12.9898 + y * 78.233) * 43_758.5453
  return n - Math.floor(n)
}

function bfsDistances(
  w      : number,
  h      : number,
  isWalk : (x: number, y: number) => boolean,
  spine  : readonly (readonly [number, number])[]
): number[][] {
  const dist  = Array.from({ length: h }, () => Array.from({ length: w }, () => Infinity))
  const queue = spine.map<[number, number]>(([x, y]) => [x, y])
  for (const [x, y] of queue) dist[y]![x] = 0

  for (let i = 0; i < queue.length; i++) {
    const [x, y] = queue[i]!
    for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]] as const) {
      const nx = x + dx
      const ny = y + dy
      if (isWalk(nx, ny) && dist[ny]![nx] === Infinity) {
        dist[ny]![nx] = dist[y]![x]! + 1
        queue.push([nx, ny])
      }
    }
  }
  return dist
}

function buildRoom(meta: (typeof ROOM_META)[number]): RoomModel {
  const entry  = WORLD[meta.key]
  const w      = Number(entry.w)
  const h      = Number(entry.h)
  const walk   = entry.walk as readonly string[]
  const isWalk = (x: number, y: number) => walk[y]?.[x] === '1'
  const spine  = ROOM_SPINES[meta.key].filter(([x, y]) => isWalk(x, y))
  const dist   = bfsDistances(w, h, isWalk, spine)

  const raw: RoomTile[] = []
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      if (isWalk(x, y)) raw.push({ far: dist[y]![x]!, rank: 0, x, y })
    }
  }

  raw.sort((a, b) => (a.far - b.far) || (tileJitter(a.x, a.y) - tileJitter(b.x, b.y)))
  for (const [idx, tile] of raw.entries()) tile.rank = (idx + 0.5) / raw.length

  return {
    anchor   : spine.at(-1)!,
    drawsPct : meta.drawsPct,
    h,
    key      : meta.key,
    label    : meta.label,
    name     : meta.name,
    resetPct : meta.resetPct,
    tiles    : raw,
    total    : raw.length,
    w
  }
}

export const ROOM_MODELS: readonly RoomModel[] = ROOM_META.map(meta => buildRoom(meta))

export const ROOM_MAP: Readonly<Record<Place, RoomModel>> = {
  bedroom : ROOM_MODELS[3]!,
  house   : ROOM_MODELS[2]!,
  lab     : ROOM_MODELS[1]!,
  pallet  : ROOM_MODELS[0]!
}

export const TOTAL_FOUR_ROOM_TILES = ROOM_MODELS.reduce((sum, room) => sum + room.total, 0)

function roomSpread(
  room       : RoomModel,
  setting    : 0 | 1,
  seedIndex  : number,
  comparison : DrawsComparison
): number {
  if (room.key === 'pallet') return comparison.spread[setting][seedIndex]!
  const base   = (setting === 0 ? room.drawsPct : room.resetPct) / 100
  const offset = SEED_OFFSETS[seedIndex % SEED_OFFSETS.length]!
  const min    = setting === 0 ? 0.25 : 0.15
  const max    = setting === 0 ? 1 : 0.98
  return Math.max(min, Math.min(max, base + offset))
}

/**
 * Continuous reach threshold for `setting` (`0` draws, `1` reset) and seed `k`
 * at `presses`.
 */
export function roomReachAt(
  room       : RoomModel,
  setting    : 0 | 1,
  seedIndex  : number,
  presses    : number,
  comparison : DrawsComparison
): number {
  if (presses <= 0) return 0
  const half = comparison.reaches[setting][seedIndex]!.half
  const frac = (1 - 2 ** (-presses / half)) / (1 - 2 ** (-comparison.end / half))
  return roomSpread(room, setting, seedIndex, comparison) * frac
}

/**
 * Reports whether `tile` has been reached by seed `k` of `setting` by `presses`.
 */
export function tileReachedBySeed(
  room       : RoomModel,
  tile       : RoomTile,
  setting    : 0 | 1,
  seedIndex  : number,
  presses    : number,
  comparison : DrawsComparison
): boolean {
  if (presses <= 0) return false
  const reach = roomReachAt(room, setting, seedIndex, presses, comparison)
  return (room.key === 'pallet' ? tile.far : tile.rank) <= reach + 1e-6
}

/**
 * Number of seeds reaching `tile` by `presses`, or `seeds.length` / `0` when
 * one seed index is spotlighted.
 */
export function roomTileSeeds(
  room       : RoomModel,
  tile       : RoomTile,
  setting    : 0 | 1,
  presses    : number,
  seed       : number | null,
  comparison : DrawsComparison
): number {
  if (seed !== null) {
    return tileReachedBySeed(room, tile, setting, seed, presses, comparison) ? comparison.seeds.length : 0
  }
  let hits = 0
  for (let k = 0; k < comparison.seeds.length; k++) {
    if (tileReachedBySeed(room, tile, setting, k, presses, comparison)) hits++
  }
  return hits
}

function seedRoomCount(
  room       : RoomModel,
  setting    : 0 | 1,
  seedIndex  : number,
  presses    : number,
  comparison : DrawsComparison
): number {
  let n = 0
  for (const tile of room.tiles) {
    if (tileReachedBySeed(room, tile, setting, seedIndex, presses, comparison)) n++
  }
  return n
}

/**
 * Median (or spotlighted seed's) reached walkable square count in `room`.
 */
export function roomCountAt(
  room       : RoomModel,
  setting    : 0 | 1,
  presses    : number,
  seed       : number | null,
  comparison : DrawsComparison
): number {
  if (presses <= 0) return 0
  if (seed !== null) return seedRoomCount(room, setting, seed, presses, comparison)
  const counts = comparison.seeds
    .map((_, k) => seedRoomCount(room, setting, k, presses, comparison))
    .toSorted((a, b) => a - b)
  return counts[counts.length >> 1]!
}

/**
 * Rounded percentage of `room`'s walkable squares reached at `presses`.
 */
export function roomPctAt(
  room       : RoomModel,
  setting    : 0 | 1,
  presses    : number,
  seed       : number | null,
  comparison : DrawsComparison
): number {
  return Math.round((roomCountAt(room, setting, presses, seed, comparison) / room.total) * 100)
}

/**
 * Combined median (or spotlighted seed's) reached squares across all four rooms.
 */
export function totalRoomSquaresAt(
  setting    : 0 | 1,
  presses    : number,
  seed       : number | null,
  comparison : DrawsComparison
): number {
  return ROOM_MODELS.reduce((sum, room) => sum + roomCountAt(room, setting, presses, seed, comparison), 0)
}
