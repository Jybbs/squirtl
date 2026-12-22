// @vitest-environment happy-dom
import { enableAutoUnmount, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'

import { RACE, type RollbackComparison } from '../../../../../docs/.vitepress/lib/results/rollback.ts'
import { ResultsRollback } from '../../../../../docs/.vitepress/theme/components/results/rollback.tsx'
import { preference, stubSize } from '../../../common/browser.ts'
import * as input from '../../../common/input.ts'

enableAutoUnmount(afterEach)

/**
 * A five-seed rollback comparison fixture exercising landed flags, missed
 * flags, rollback bars, and a keep-the-doubling verdict.
 */
const COMPARISON: RollbackComparison = {
  end: 1_200_000,
  flags: [
    {
      event: 'EVENT_OAK_APPEARED_IN_PALLET',
      presses: [
        [12_000, 15_000, 13_000, 12_000, 16_000],
        [11_000, 14_000, 13_000, 13_000, 15_000]
      ]
    },
    {
      event: 'EVENT_GOT_POKEDEX',
      presses: [
        [640_000, 760_000, 880_000, 820_000, 1_060_000],
        [980_000, null, null, 1_150_000, null]
      ]
    }
  ],
  goal: 'EVENT_GOT_POKEDEX',
  range: [1, 3],
  runs: [
    [
      {
        deepest: 12,
        rollbacks: [
          { at: 40_000, depth: 3 },
          { at: 200_000, depth: 12 }
        ]
      },
      { deepest: 6, rollbacks: [{ at: 50_000, depth: 6 }] },
      { deepest: 24, rollbacks: [{ at: 60_000, depth: 24 }] },
      { deepest: 6, rollbacks: [{ at: 70_000, depth: 6 }] },
      { deepest: 12, rollbacks: [{ at: 80_000, depth: 12 }] }
    ],
    [
      {
        deepest: 3,
        rollbacks: [
          { at: 30_000, depth: 2 },
          { at: 90_000, depth: 3 }
        ]
      },
      { deepest: 3, rollbacks: [{ at: 50_000, depth: 3 }] },
      { deepest: 3, rollbacks: [{ at: 60_000, depth: 3 }] },
      { deepest: 3, rollbacks: [{ at: 70_000, depth: 3 }] },
      { deepest: 3, rollbacks: [{ at: 80_000, depth: 3 }] }
    ]
  ],
  seeds: [1, 2, 3, 4, 5]
}

/**
 * Captures animation-frame callbacks under a fixed clock for playback tests.
 */
function stubFrames() {
  const callbacks: FrameRequestCallback[] = []
  vi.stubGlobal('requestAnimationFrame', (cb: FrameRequestCallback) => {
    callbacks.push(cb)
    return callbacks.length
  })
  vi.stubGlobal('cancelAnimationFrame', vi.fn<(id: number) => void>())
  vi.spyOn(performance, 'now').mockReturnValue(1000)
  return callbacks
}

describe('ResultsRollback layout', () => {
  it('draws nothing when no rollback comparison is committed', () => {
    expect(mount(ResultsRollback).html()).toBe('')
  })

  it('opens at the run end with the verdict heading, key, flag tracks, and seed bars', async () => {
    const resize = stubSize()
    const wrapper = mount(ResultsRollback, { props: { comparison: COMPARISON } })

    resize(340, 120)
    await nextTick()

    expect([
      wrapper.get('p').text(),
      wrapper.get('.results-rollback-play').text(),
      wrapper.get('.results-rollback-at').text(),
      wrapper.findAll('.results-rollback-flag').length,
      wrapper.findAll('.results-rollback-goal').length,
      wrapper.findAll('.results-rollback-seed').length
    ]).toStrictEqual([
      'Pokédex sooner 96%, p\u00A00.016: Keep the doubling',
      'PLAY',
      '1.20M PRESSES',
      2,
      1,
      5
    ])
  })
})

describe('ResultsRollback with no dead group', () => {
  it('handles zero rollbacks and sub-thousand press counts cleanly', async () => {
    preference.value = 'reduce'
    const empty = COMPARISON.seeds.map(() => ({ deepest: 0, rollbacks: [] }))
    const tiny: RollbackComparison = {
      ...COMPARISON,
      end: 800,
      flags: [
        {
          event: 'EVENT_GOT_POKEDEX',
          presses: [
            [400, 500, 600, 700, 800],
            [500, 600, 700, 800, null]
          ]
        }
      ],
      runs: [empty, empty]
    }
    const wrapper = mount(ResultsRollback, { attachTo: document.body, props: { comparison: tiny } })

    expect([wrapper.get('p').text(), wrapper.get('.results-rollback-at').text()]).toStrictEqual([
      'No group died: Keep 1 to 3',
      '800 PRESSES'
    ])

    await wrapper.get('.results-rollback-play').trigger('click')
    await nextTick()
    expect(wrapper.get('.results-rollback-at').text()).toBe('100 PRESSES')
  })
})

describe('ResultsRollback reduced motion', () => {
  it('jumps between start and end under reduced motion without playing frames', async () => {
    preference.value = 'reduce'
    const wrapper = mount(ResultsRollback, { attachTo: document.body, props: { comparison: COMPARISON } })
    const button = wrapper.get('.results-rollback-play')

    await button.trigger('click')
    await nextTick()
    expect([
      wrapper.get('.results-rollback-at').text(),
      wrapper.findAll('.results-rollback-asleep').length
    ]).toStrictEqual(['10K PRESSES', 2])

    await button.trigger('click')
    await nextTick()
    expect([
      wrapper.get('.results-rollback-at').text(),
      wrapper.findAll('.results-rollback-woke').length
    ]).toStrictEqual(['1.20M PRESSES', 2])
  })
})

describe('ResultsRollback playback', () => {
  it('plays through animation frames and stops when the slider scrubs or finishes', async () => {
    const callbacks = stubFrames()
    const wrapper = mount(ResultsRollback, { attachTo: document.body, props: { comparison: COMPARISON } })
    const button = wrapper.get('.results-rollback-play')
    const thumb = wrapper.get('[role="slider"]')

    await button.trigger('click')
    await nextTick()
    callbacks.pop()!(1000 + RACE.length / 2)
    await nextTick()
    expect([button.text(), wrapper.get('.results-rollback-at').text() !== '1.20M PRESSES']).toStrictEqual([
      'PAUSE',
      true
    ])

    await input.pressKeys(thumb, 'Home')
    await nextTick()
    expect([button.text(), wrapper.get('.results-rollback-at').text()]).toStrictEqual(['PLAY', '10K PRESSES'])

    await button.trigger('click')
    await nextTick()
    callbacks.pop()!(1000 + RACE.length)
    await nextTick()
    expect([button.text(), wrapper.get('.results-rollback-at').text()]).toStrictEqual([
      'PLAY',
      '1.20M PRESSES'
    ])
  })

  it('pauses cleanly when Play is clicked while playing', async () => {
    stubFrames()
    const wrapper = mount(ResultsRollback, { attachTo: document.body, props: { comparison: COMPARISON } })
    const button = wrapper.get('.results-rollback-play')

    await button.trigger('click')
    await nextTick()
    await button.trigger('click')
    await nextTick()
    expect(button.text()).toBe('PLAY')
  })
})
