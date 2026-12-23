// @vitest-environment happy-dom
import { type VueWrapper, enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick, ref } from 'vue'

import {
  DEFAULT_DRAWS,
  EXAMPLE_DRAWS_INPUT,
  buildComparison
} from '../../../../../docs/.vitepress/lib/results/draws.ts'
import { clearRoomGrayCache } from '../../../../../docs/.vitepress/lib/results/draws-paint.ts'
import * as browser from '../../../common/browser.ts'
import { Recorder } from '../../../common/canvas.ts'

const dark = ref(false)

vi.mock('vitepress', () => ({
  useData: () => ({ isDark: dark })
}))

const { ResultsDraws } = await import('../../../../../docs/.vitepress/theme/components/results/draws.tsx')

class GridRecorder extends Recorder {
  lineWidth = 1
  strokeStyle = ''
  strokeRect(): void {}
}

enableAutoUnmount(afterEach)

let rafCallbacks: ((now: number) => void)[] = []
let nextRafId = 1

beforeEach(() => {
  dark.value = false
  browser.preference.value = 'reduce'
  clearRoomGrayCache()
  rafCallbacks = []
  nextRafId = 1
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(new GridRecorder() as never)
  vi.spyOn(HTMLImageElement.prototype, 'decode').mockResolvedValue()
  vi.stubGlobal('requestAnimationFrame', (cb: (now: number) => void) => {
    rafCallbacks.push(cb)
    return nextRafId++
  })
  vi.stubGlobal('cancelAnimationFrame', () => {
    rafCallbacks = []
  })
})

async function mounted(
  preference: typeof browser.preference.value = 'reduce',
  props: Record<string, unknown> = {}
): Promise<VueWrapper> {
  browser.preference.value = preference
  const wrapper = mount(ResultsDraws, { attachTo: document.body, props })
  await flushPromises()
  await nextTick()
  return wrapper
}

describe('ResultsDraws structure and rooms', () => {
  it('renders Take P’s header, 4 room tabs, paired canvases, 6 seed cards, and 7 flag rows', async () => {
    const wrapper = await mounted()

    expect(wrapper.text()).toContain('KEEP THE DRAWS')
    expect(wrapper.text()).toContain('VS RESET ONTO WINNER')
    expect(wrapper.text()).toContain('POKéDEX SOONER')
    expect(wrapper.text()).toContain('100%')
    expect(wrapper.text()).toContain('0.004')
    expect(wrapper.get('.results-draws-kpis').text()).toContain('630/402')
    expect(wrapper.findAll('.results-draws-room-tab')).toHaveLength(4)
    expect(wrapper.findAll('.results-draws-seed')).toHaveLength(6)
    expect(wrapper.findAll('.results-draws-flag')).toHaveLength(7)
    expect(wrapper.findAll('canvas')).toHaveLength(6)
    expect(wrapper.findAll('.results-draws-ecute')).toHaveLength(2)
    expect(wrapper.text()).toBePublishedProse()
  })

  it('switches rooms on tab click and updates the focused paired room stage', async () => {
    const wrapper = await mounted()
    const tabs = wrapper.findAll('.results-draws-room-tab')

    expect(wrapper.get('.results-draws-room-heading').text()).toBe('PALLET TOWN')
    await tabs[1]!.trigger('click')
    await flushPromises()

    expect(wrapper.get('.results-draws-room-heading').text()).toBe('OAK’S LAB')
    expect(tabs[1]!.attributes('aria-pressed')).toBe('true')
    expect(tabs[0]!.attributes('aria-pressed')).toBe('false')
  })
})

describe('ResultsDraws seeds and flag snapping', () => {
  it('spotlights a seed across KPIs and flags, showing UNSET for censored seeds', async () => {
    const wrapper = await mounted()
    const seeds = wrapper.findAll('.results-draws-seed')

    await seeds[3]!.trigger('click')
    await nextTick()
    expect(wrapper.text()).toContain('S3 SQ')
    expect(wrapper.text()).toContain('540/380')
    expect(wrapper.text()).toContain('UNSET')
    expect(
      wrapper.findAll('.results-draws-f-unset').map((dot) => dot.classes().includes('text-heath-mark'))
    ).toStrictEqual([true, true])

    await seeds[3]!.trigger('click')
    await nextTick()
    expect(wrapper.text()).toContain('MEDIAN SQ')

    await seeds[1]!.trigger('click')
    await seeds[0]!.trigger('click')
    await nextTick()
    expect(wrapper.text()).toContain('MEDIAN SQ')
  })

  it('snaps the press clock when clicking a flag row and updates on slider scrub', async () => {
    const wrapper = await mounted()
    const flags = wrapper.findAll('.results-draws-flag')
    const readout = () => wrapper.get('.results-draws-readout').text()

    await flags[0]!.trigger('click')
    await nextTick()
    expect(readout()).toBe('13K')

    const slider = wrapper.get<HTMLInputElement>('.results-draws-range')
    slider.element.value = '0'
    await slider.trigger('input')
    await nextTick()
    expect(readout()).toBe('0')

    slider.element.value = '1000'
    await slider.trigger('input')
    await nextTick()
    expect(readout()).toBe('1.20M')
  })
})

describe('ResultsDraws playback', () => {
  it('steps forward cleanly on Replay under reduced motion without starting RAF', async () => {
    const wrapper = await mounted('reduce')
    const playBtn = wrapper.get('.results-draws-play')

    expect([playBtn.text(), rafCallbacks.length]).toStrictEqual(['REPLAY', 0])
    await playBtn.trigger('click')
    await nextTick()
    expect(wrapper.get('.results-draws-readout').text()).toBe('220K')

    await playBtn.trigger('click')
    await nextTick()
    expect(wrapper.get('.results-draws-readout').text()).toBe('544K')
  })

  it('autoplays and toggles pause/replay when motion is allowed, stopping on reduced motion', async () => {
    const nowSpy = vi.spyOn(performance, 'now').mockReturnValue(1000)
    const wrapper = await mounted('no-preference')
    const playBtn = wrapper.get('.results-draws-play')

    expect(playBtn.text()).toBe('PAUSE')
    rafCallbacks.shift()!(3000)
    await nextTick()
    expect(wrapper.get('.results-draws-readout').text()).not.toBe('0')

    rafCallbacks.shift()!(7000)
    await nextTick()
    expect(wrapper.get('.results-draws-readout').text()).toBe('1.20M')

    await playBtn.trigger('click')
    await wrapper.findAll('.results-draws-flag')[2]!.trigger('click')
    await playBtn.trigger('click')
    await nextTick()
    expect(playBtn.text()).toBe('PAUSE')

    browser.preference.value = 'reduce'
    await nextTick()
    expect([playBtn.text(), wrapper.get('.results-draws-readout').text()]).toStrictEqual(['REPLAY', '1.20M'])
    nowSpy.mockRestore()
  })
})

describe('ResultsDraws schemes and custom verdicts', () => {
  it('re-renders canvases in dark scheme and supports custom comparison verdicts', async () => {
    const custom = buildComparison({
      ...EXAMPLE_DRAWS_INPUT,
      presses: {
        ...EXAMPLE_DRAWS_INPUT.presses,
        EVENT_GOT_POKEDEX: [
          [null, null, null, null, null],
          [500_000, 600_000, 700_000, 800_000, 900_000]
        ]
      },
      rooms: {
        ...EXAMPLE_DRAWS_INPUT.rooms,
        house: [EXAMPLE_DRAWS_INPUT.rooms.house[0], EXAMPLE_DRAWS_INPUT.rooms.house[0]],
        lab: [EXAMPLE_DRAWS_INPUT.rooms.lab[1], EXAMPLE_DRAWS_INPUT.rooms.lab[0]]
      }
    })
    const wrapper = await mounted('reduce', { comparison: custom })
    expect(wrapper.text()).toContain('KEEP THE RESET')
    expect(wrapper.text()).toContain('UNSET')
    const unset = wrapper.get('.results-draws-goal').findAll('.results-draws-f-unset')
    expect(unset.map((dot) => dot.classes().includes('text-denim-mark'))).toStrictEqual([true])
    expect(unset[0]!.attributes('style')).toContain('left: 98%')
    const tabs = wrapper.findAll('.results-draws-room-tab')
    expect(tabs[1]!.text()).toMatch(/−\d+ SQ/u)
    expect(tabs[2]!.text()).toBe('HOUSE0 SQ')
    await tabs[1]!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.results-draws-badge').text()).toBe('−23 SQ · 63% VS 90%')

    dark.value = true
    await flushPromises()
    await nextTick()
    expect(wrapper.findAll('canvas')).toHaveLength(6)
    expect(DEFAULT_DRAWS.verdict.word).toBe('KEEP THE DRAWS')
  })
})
