import { type VNode, defineComponent } from 'vue'

import { useEased } from '../../../lib/results/aggregate-columns.ts'
import { TICK } from '../kit/plots.tsx'

/**
 * The baseline of a confidence interval and the offset for each wrapped line.
 */
const HEIGHT = { bounds: 220, wrap: 6 } as const

/**
 * Sets a share as its numeral in whole points, counting along from the share
 * it last set over one glide, at once under reduced motion.
 */
export const Points = defineComponent({
  name: 'Points',
  props: { share: { required: true, type: Number }, still: { required: true, type: Boolean } },
  setup: (props) => {
    const shown = useEased(
      () => props.share,
      () => props.still
    )
    return () => <tspan>{shown.value}</tspan>
  }
})

/**
 * Draws the interval from `from` to `to` under the column standing at `x`,
 * on one line where `wide` holds and on two otherwise, its figures counting
 * along with the means.
 */
export function drawBounds(from: number, to: number, still: boolean, wide: boolean, x: number): VNode {
  return (
    <text class={TICK} text-anchor="middle" x={x} y={wide ? HEIGHT.bounds : HEIGHT.bounds - HEIGHT.wrap}>
      {wide ? (
        <>
          {'['}
          <Points share={from} still={still} />
          {', '}
          <Points share={to} still={still} />
          {']'}
        </>
      ) : (
        <>
          <tspan x={x} y={HEIGHT.bounds - HEIGHT.wrap}>
            {'['}
            <Points share={from} still={still} />
            {','}
          </tspan>
          <tspan x={x} y={HEIGHT.bounds + HEIGHT.wrap}>
            <Points share={to} still={still} />
            {']'}
          </tspan>
        </>
      )}
    </text>
  )
}
