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
 * Mounts the comparison and plays it to step 549 of the scrub, short of the
 * run's end.
 */
async function midRace() {
  const callbacks = stubFrames()
  const wrapper = mount(ResultsRollback, { attachTo: document.body, props: { comparison: COMPARISON } })

  await wrapper.get('.results-rollback-play').trigger('click')
  await nextTick()
  callbacks.pop()!(1000 + (RACE.length * 549) / RACE.steps)
  await nextTick()

  return wrapper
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
      'Pokédex sooner 96%, p\u00A00.008: Keep the doubling',
      'PLAY',
      '1.20M PRESSES',
      2,
      1,
      5
    ])
  })
})

describe('ResultsRollback mid-race', () => {
  it('counts each seed’s rollbacks and deepest depth so far and fills their bars to scale', async () => {
    const seeds = (await midRace()).findAll('.results-rollback-seed')

    expect(
      seeds.map((seed) => seed.findAll('.results-rollback-bar-row').map((bar) => bar.text()))
    ).toStrictEqual([
      ['2', '2', '12', '3'],
      ['1', '1', '6', '3'],
      ['1', '1', '24', '3'],
      ['1', '1', '6', '3'],
      ['1', '1', '12', '3']
    ])
    expect(
      [seeds[0]!, seeds[2]!].map((seed) =>
        seed.findAll('.results-rollback-grow').map((grow) => grow.attributes('style'))
      )
    ).toStrictEqual(
      [
        ['100', '100', '50', '12.5'],
        ['50', '50', '100', '12.5']
      ].map((widths) => widths.map((width) => `inline-size: ${width}%;`))
    )
  })
})

describe('ResultsRollback mid-race flag rows', () => {
  it('lands only the runs the cursor has reached, beside each range’s count', async () => {
    const rows = (await midRace()).findAll('.results-rollback-flag')

    expect(
      rows.map((row) => row.findAll('.results-rollback-stats .whitespace-nowrap').map((set) => set.text()))
    ).toStrictEqual([
      ['DOUBLING 5 OF 5', 'FIXED 5 OF 5'],
      ['DOUBLING 2 OF 5', 'FIXED 0 OF 5']
    ])
    expect(rows.map((row) => row.findAll('.results-rollback-land').length)).toStrictEqual([10, 2])
  })

  it('draws the NOT SET lane where a seed never set the flag, and the axis ticks', async () => {
    const tracks = (await midRace()).findAll('.results-rollback-track-box')

    expect(tracks.map((track) => track.findAll('rect').length)).toStrictEqual([0, 1])
    expect(tracks[1]!.findAll('text').map((label) => label.text())).toStrictEqual([
      'S1',
      'S2',
      'S3',
      'S4',
      'S5',
      '10K',
      '100K',
      '300K',
      'NOT SET'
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
