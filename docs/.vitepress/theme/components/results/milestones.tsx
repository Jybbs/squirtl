import { computed, defineComponent, ref } from 'vue'

import * as milestones                         from '../../../lib/results/milestones.ts'
import { useChoice }                           from '../../../lib/widgets/choice.ts'
import { LABEL }                               from '../kit/widget.ts'
import { drawDial, drawPlacard, drawRail, drawTray } from './milestones-parts.tsx'

/**
 * The label over the milestone panel and the accessible name of its five group
 * dials.
 */
const WORDS = {
  dials : 'Inspect a group’s runs across the seven flags',
  label : 'Share of each group’s last evaluation episodes setting each flag'
}

/**
 * Guided seven-flag milestone stepper over five clickable radial arc dials:
 * step across every flag from Oak's appearance in Pallet Town to the Pokédex
 * with a plain summary and five circular gauges, and select any group's dial
 * to inspect its seven-flag reach strip and per-seed episode counts in the
 * docked profile tray beneath. Draws nothing until a run is committed under
 * `docs/runs/`.
 */
export const ResultsMilestones = defineComponent({
  name  : 'ResultsMilestones',
  setup : () => {
    const data = milestones.milestonesOf()
    if (data === null) return () => null

    const stepValues    = data.stops.map((_, n) => `step-${n}`)
    const groupValues   = data.groups.map(({ group }) => group.id)
    const groupsById    = new Map(data.groups.map(entry => [entry.group.id, entry]))
    const selectedStep  = ref(stepValues[data.initialStep]!)
    const selectedGroup = ref(data.initialGroup)
    const stepChoice    = useChoice(stepValues, () => {}, selectedStep)
    const groupChoice   = useChoice(groupValues, () => {}, selectedGroup)
    const stepIndex     = computed(() => stepValues.indexOf(selectedStep.value))
    const focusedGroup  = computed(() => groupsById.get(selectedGroup.value)!)

    const move = (delta: number) => {
      const next = Math.max(0, Math.min(data.stops.length - 1, stepIndex.value + delta))
      selectedStep.value = stepValues[next]!
    }

    return () => {
      const n = stepIndex.value
      return (
        <div class="results-milestones">
          <span class={LABEL}>{WORDS.label}</span>
          <div class="results-milestones-shell">
            {drawRail(data, stepChoice, stepValues, n, move)}
            <div class="results-milestones-body">
              {drawPlacard(data, n)}
              <div {...groupChoice.root.value} aria-label={WORDS.dials} class="results-milestones-dials">
                {data.groups.map(entry =>
                  drawDial(entry, data.stops.length, n, groupChoice.item(entry.group.id)))}
              </div>
            </div>
            {drawTray(focusedGroup.value, data.stops, n)}
          </div>
        </div>
      )
    }
  }
})
