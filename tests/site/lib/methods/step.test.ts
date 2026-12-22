import { describe, expect, it } from 'vitest'

import * as step from '../../../../docs/.vitepress/lib/methods/step.ts'

describe('STEPS', () => {
  it('walks the bedroom floor and back, each change of direction turning and stepping in one press', () => {
    expect(step.STEPS.map((each) => [each.press, each.from, each.move])).toStrictEqual([
      ['right', [3, 6], [1, 0]],
      ['right', [4, 6], [1, 0]],
      ['up', [5, 6], [0, -1]],
      ['up', [5, 5], [0, -1]],
      ['a', [5, 4], null],
      ['left', [5, 4], [-1, 0]],
      ['down', [4, 4], [0, 1]],
      ['down', [4, 5], [0, 1]],
      [null, [4, 6], null],
      ['left', [4, 6], [-1, 0]]
    ])
  })

  it('moves the read between frame 1 and frame 2 from one step to the next', () => {
    expect(step.STEPS.map((each) => each.read)).toStrictEqual([1, 2, 1, 2, 1, 2, 1, 2, 1, 2])
  })

  it('scrolls a straight walk from the first read and a turn-and-walk from the second', () => {
    expect(step.STEPS[1]!.frames.map((frame) => frame.pixels)).toStrictEqual([
      0, 0, 2, 2, 4, 4, 6, 6, 8, 8, 10, 10, 12, 12, 14, 14, 16, 16, 16
    ])
    expect(step.STEPS[5]!.frames.map((frame) => frame.pixels)).toStrictEqual([
      0, 0, 0, 0, 2, 2, 4, 4, 6, 6, 8, 8, 10, 10, 12, 12, 14, 14, 16
    ])
  })

  it('turns Blue on the first read and starts his walk on the second when changing direction', () => {
    expect(step.STEPS[2]!.frames.map((frame) => [frame.facing, frame.stance]).slice(0, 5)).toStrictEqual([
      ['right', 'standing'],
      ['right', 'standing'],
      ['right', 'standing'],
      ['up', 'standing'],
      ['up', 'standing']
    ])
  })

  it('turns Blue in place without moving when pressing into a blocked square', () => {
    const [blocked] = step.stepsOf(['up'], step.START)

    expect([blocked!.move, blocked!.frames.at(-1)!.facing]).toStrictEqual([null, 'up'])
  })

  it('walks partway through a square in the walking frame, alternating feet down the rows', () => {
    expect(step.STEPS[5]!.frames.map((frame) => frame.stance)).toContain('walking')
    expect(step.STEPS[6]!.frames.map((frame) => frame.stance)).toContain('mirrored')
  })
})

describe('the sheet', () => {
  it('centers the view on Blue’s pixels into his walk', () => {
    expect([
      step.viewAt(step.STEPS[1]!, 1),
      step.viewAt(step.STEPS[1]!, 10),
      step.viewAt(step.STEPS[1]!, 19)
    ]).toStrictEqual([
      [4, 6],
      [4.5, 6],
      [5, 6]
    ])
  })

  it.each([
    [0, { f: 1, s: 0 }],
    [18, { f: 19, s: 0 }],
    [189, { f: 19, s: 9 }]
  ])('reads position %i as its step and frame', (at, cell) => {
    expect(step.cellOf(at)).toStrictEqual(cell)
  })

  it('describes a position by its step, its press, and its frame', () => {
    expect([step.describe(0), step.describe(152)]).toStrictEqual([
      'Step 1, Right, frame 1 of 19',
      'Step 9, No press, frame 1 of 19'
    ])
  })

  it.each([
    [22, 3, 0.5],
    [22, 18, 1],
    [22, 22, 1],
    [22, 23, 0.14]
  ])('at %i shows cell %i at strength %f', (at, cell, strength) => {
    expect(step.strengthOf(at, cell)).toBe(strength)
  })
})
