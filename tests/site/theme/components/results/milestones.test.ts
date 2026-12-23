// @vitest-environment happy-dom
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'

import { held } from '../../../common/results.ts'

const { ResultsMilestones } =
  await import('../../../../../docs/.vitepress/theme/components/results/milestones.tsx')

enableAutoUnmount(afterEach)

describe('ResultsMilestones', () => {
  it('draws nothing until a run is committed', () => {
    held.runs = false
    expect(mount(ResultsMilestones).html()).toBe('')
  })

  it(
    'opens on the furthest reached flag with a frontier divider, notched 99% arc, and S4 miss in the ' +
      'docked tray',
    () => {
      held.runs = true
      const wrapper = mount(ResultsMilestones)
      const steps = wrapper.findAll('.results-milestones-step')
      const dials = wrapper.findAll('.results-milestones-dial')
      const arcs = wrapper.findAll('.results-milestones-arc')

      expect(steps).toHaveLength(7)
      expect(steps[3]!.attributes('data-state')).toBe('on')
      expect(wrapper.find('.results-milestones-frontier').text()).toBe('Frontier')
      expect(dials).toHaveLength(5)
      expect(dials[2]!.attributes('data-state')).toBe('on')
      expect(arcs).toHaveLength(2)
      expect(wrapper.findAll('.results-milestones-track[stroke-dasharray]')).toHaveLength(3)
      expect(arcs[0]!.attributes('stroke-dasharray')).not.toBe(arcs[1]!.attributes('stroke-dasharray'))
      expect(wrapper.find('.results-milestones-tray').text()).toContain('PPO, curriculum')
      expect(wrapper.find('.results-milestones-tray').text()).toContain('S429/30')
      expect(wrapper.findAll('.results-milestones-seed-miss')).toHaveLength(1)
      expect(wrapper.findAll('.results-milestones-spark-pip-hit')).toHaveLength(4)
      expect(wrapper.findAll('.results-milestones-spark-pip-cur')).toHaveLength(1)
      expect(wrapper.text()).toBePublishedProse()
    }
  )
})

describe('ResultsMilestones’s controls', () => {
  it('steps across flags through the previous/next buttons and the stepper radio group', async () => {
    held.runs = true
    const wrapper = mount(ResultsMilestones)
    const prev = wrapper.find('button[aria-label="Previous flag"]')
    const next = wrapper.find('button[aria-label="Next flag"]')

    await next.trigger('click')
    expect(wrapper.find('.results-milestones-placard').text()).toContain('Battled the rival')
    expect(wrapper.find('.results-milestones-nav-label').text()).toContain('Step 5 of 7 · Ahead (0%)')
    expect(wrapper.findAll('.results-milestones-arc')).toHaveLength(0)

    await prev.trigger('click')
    expect(wrapper.find('.results-milestones-placard').text()).toContain('Got the starter')

    const steps = wrapper.findAll('.results-milestones-step')
    await steps[0]!.trigger('click')
    expect(prev.attributes('disabled')).toBe('')
    await steps[6]!.trigger('click')
    expect(next.attributes('disabled')).toBe('')
    expect(wrapper.find('.results-milestones-placard').text()).toContain('Got the Pokédex')
  })

  it('switches the docked profile tray when another group dial is clicked', async () => {
    held.runs = true
    const wrapper = mount(ResultsMilestones)
    const dials = wrapper.findAll('.results-milestones-dial')

    await dials[1]!.trigger('click')
    expect(dials[1]!.attributes('data-state')).toBe('on')
    expect(wrapper.find('.results-milestones-tray').text()).toContain('60 of 60 episodes on flag 4')
    expect(wrapper.findAll('.results-milestones-seed-miss')).toHaveLength(0)

    await dials[0]!.trigger('click')
    expect(wrapper.find('.results-milestones-tray').text()).toContain('0 of 30 episodes on flag 4')
    expect(wrapper.findAll('.results-milestones-seed-miss')).toHaveLength(0)
    expect(wrapper.findAll('.results-milestones-spark-pip-hit')).toHaveLength(0)
  })
})

describe('ResultsMilestones’s keyboard', () => {
  it('moves focus along the stepper and the dials on arrow, Home, and End keys', async () => {
    held.runs = true
    const wrapper = mount(ResultsMilestones, { attachTo: document.body })
    const steps = wrapper.findAll<HTMLButtonElement>('.results-milestones-step')
    const dials = wrapper.findAll<HTMLButtonElement>('.results-milestones-dial')

    const focusIn = (list: typeof steps) => list.findIndex((item) => item.element === document.activeElement)
    const press = async (list: typeof steps, key: string) => {
      await list[focusIn(list)]!.trigger('keydown', { key })
      await flushPromises()
      return focusIn(list)
    }

    steps[3]!.element.focus()
    await steps[3]!.trigger('focus')
    expect([
      await press(steps, 'ArrowRight'),
      await press(steps, 'End'),
      await press(steps, 'Home'),
      await press(steps, 'ArrowLeft')
    ]).toStrictEqual([4, 6, 0, 6])

    dials[2]!.element.focus()
    await dials[2]!.trigger('focus')
    expect([
      await press(dials, 'ArrowRight'),
      await press(dials, 'End'),
      await press(dials, 'Home')
    ]).toStrictEqual([3, 4, 0])
  })
})

describe('ResultsMilestones’s figures', () => {
  it('writes each dial’s share, runs, and furthest flag, and marks each reached step', () => {
    held.runs = true
    const wrapper = mount(ResultsMilestones)
    const dials = wrapper.findAll('.results-milestones-dial')

    expect(dials.map((dial) => dial.find('.results-milestones-ring-val').text())).toStrictEqual([
      '0%',
      '100%',
      '98%',
      '0%',
      '0%'
    ])
    expect(dials[2]!.attributes('aria-label')).toBe(
      'PPO, curriculum: 98%, 59 of 60 episodes, 2 of 2 runs, reached 4 of 7 flags'
    )
    expect(dials[2]!.find('.results-milestones-dial-detail').text()).toBe('2 of 2 runs · 4/7')
    expect(wrapper.find('.results-milestones-spark').attributes('aria-label')).toBe(
      'PPO, curriculum reached 4 of 7 flags at its last evaluation'
    )
    expect(wrapper.findAll('.results-milestones-step-hit')).toHaveLength(4)
  })
})
