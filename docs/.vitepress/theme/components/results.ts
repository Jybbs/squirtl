import { ResultsAggregate }  from './results/aggregate.tsx'
import { ResultsArgmax }     from './results/argmax.tsx'
import { ResultsComparison } from './results/comparison.tsx'
import { ResultsCurves }     from './results/curves.tsx'
import { ResultsMilestones } from './results/milestones.tsx'

/**
 * The widgets a page of the Results section closes a part on.
 */
export const RESULTS = [
  ResultsAggregate, ResultsArgmax, ResultsComparison, ResultsCurves, ResultsMilestones
] as const
