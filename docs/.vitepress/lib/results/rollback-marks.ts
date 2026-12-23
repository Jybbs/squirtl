import { spriteMarkup } from '../drawing/sprites.ts'
import { frameFor, spriteMark } from '../game/actors.ts'
import { spriteShades } from '../identity/identity.ts'

/**
 * Each flag's short name in capitals for the row label and title case for the
 * verdict heading.
 */
const NAMES: Readonly<Record<string, { short: string; title: string }>> = {
  EVENT_BATTLED_RIVAL_IN_OAKS_LAB: { short: 'RIVAL BATTLE', title: 'Rival battle' },
  EVENT_FOLLOWED_OAK_INTO_LAB: { short: 'INTO THE LAB', title: 'Into the lab' },
  EVENT_GOT_OAKS_PARCEL: { short: 'OAK’S PARCEL', title: 'Oak’s parcel' },
  EVENT_GOT_POKEDEX: { short: 'POKéDEX', title: 'Pokédex' },
  EVENT_GOT_STARTER: { short: 'STARTER', title: 'Starter' },
  EVENT_OAK_APPEARED_IN_PALLET: { short: 'OAK APPEARS', title: 'Oak appears' },
  EVENT_OAK_ASKED_TO_CHOOSE_MON: { short: 'ASKED TO CHOOSE', title: 'Asked to choose' }
}

/**
 * The game's objects that `spriteMark` leaves out, redrawn on its 16-pixel
 * grid in its four shades: the lab's door, the table holding the three Poké
 * Balls, Oak's parcel, and the Pokédex.
 */
const ITEMS: Readonly<Record<'door' | 'parcel' | 'pokedex' | 'table', readonly string[]>> = {
  door: [
    '0000000000000000',
    '3333333333333333',
    '3111111111111113',
    '3122222222222213',
    '3333333333333333',
    '3111111111111113',
    '3113333333333113',
    '3113222222223113',
    '3113222222223113',
    '3113222222223113',
    '3113222222223113',
    '3113222222323113',
    '3113222222223113',
    '3113222222223113',
    '3113222222223113',
    '3333333333333333'
  ],
  parcel: [
    '0000000000000000',
    '0000000000000000',
    '0000000000000000',
    '0000000330000000',
    '0000003003000000',
    '0333333333333330',
    '0311111311111130',
    '0311111311111130',
    '0333333333333330',
    '0322222322222230',
    '0322222322222230',
    '0322222322222230',
    '0322222322222230',
    '0333333333333330',
    '0000000000000000',
    '0000000000000000'
  ],
  pokedex: [
    '0000000000000000',
    '0033333333333000',
    '0032222222222300',
    '0032333322222300',
    '0032311322222300',
    '0032311322222300',
    '0032333322222300',
    '0032222222222300',
    '0032222222222300',
    '0032233333322300',
    '0032222222222300',
    '0032233333322300',
    '0032222222222300',
    '0033333333333300',
    '0003333333333000',
    '0000000000000000'
  ],
  table: [
    '0000000000000000',
    '0000000000000000',
    '0000000000000000',
    '0000000000000000',
    '0330003300033000',
    '3223032230322303',
    '3113031130311303',
    '0330003300033000',
    '3333333333333333',
    '3111111111111113',
    '3222222222222223',
    '3333333333333333',
    '0300000000000030',
    '0300000000000030',
    '0300000000000030',
    '0000000000000000'
  ]
}

/**
 * The sprite or redrawn object marking each flag's moment.
 */
const MARKED: Readonly<Record<string, 'ball' | 'oak' | 'rival' | keyof typeof ITEMS>> = {
  EVENT_BATTLED_RIVAL_IN_OAKS_LAB: 'rival',
  EVENT_FOLLOWED_OAK_INTO_LAB: 'door',
  EVENT_GOT_OAKS_PARCEL: 'parcel',
  EVENT_GOT_POKEDEX: 'pokedex',
  EVENT_GOT_STARTER: 'ball',
  EVENT_OAK_APPEARED_IN_PALLET: 'oak',
  EVENT_OAK_ASKED_TO_CHOOSE_MON: 'table'
}

/**
 * Formats the display name of flag `event` in short capitals and title case.
 */
export function labelOf(event: string): { short: string; title: string } {
  const known = NAMES[event]
  if (known) return known
  const words = event.replace(/^EVENT_/u, '').replaceAll('_', ' ')
  return {
    short: words.toUpperCase(),
    title: words.charAt(0).toUpperCase() + words.slice(1).toLowerCase()
  }
}

/**
 * Draws flag `event`'s 16-pixel mark as an SVG element for use beside text.
 */
export function markOf(event: string): string {
  const name = MARKED[event] ?? 'ball'
  if (name in ITEMS) {
    const grid = ITEMS[name as keyof typeof ITEMS]
    const body = spriteMarkup(grid, { fills: spriteShades, size: 1, x: 0, y: 0 })
    return `<svg viewBox="0 0 16 16" shape-rendering="crispEdges">${body}</svg>`
  }
  const svg = spriteMark(name as 'ball' | 'oak' | 'rival')
  const match = /viewBox="0 0 (\d+)/u.exec(svg)
  const side = match ? Number(match[1]) : 16
  const inner = svg.replaceAll(/^<svg[^>]*>|<\/svg>$/gu, '')
  return (
    `<svg viewBox="0 0 16 16" shape-rendering="crispEdges">` +
    `<g transform="scale(${16 / side})">${inner}</g></svg>`
  )
}

/**
 * Blue's overworld sprite facing right as the race cursor stands at position
 * `at`, standing at either end and stepping between his two walking frames
 * along the way.
 */
export function blueAt(at: number, steps: number): string {
  const stance = at <= 0 || at >= steps ? 'standing' : Math.floor(at / 6) % 2 ? 'walking' : 'standing'
  const pose = frameFor('player', 'right', stance)
  return spriteMarkup(pose.grid, { fills: spriteShades, mirror: pose.mirrored, size: 1, x: 0, y: 0 })
}
