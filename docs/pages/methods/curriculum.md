# Curriculum

A run of PQN or PPO can learn the walk to its goal backward, starting its training episodes partway along a demonstration, the shortest episode of an earlier run that reached the same goal, such as the one a [search](./search.md) finds, and moving each start back toward Blue's bedroom as the agent succeeds from it. Salimans and Chen[^salimans2018] learn Montezuma's Revenge from a single demonstration this way, and the windows each start is drawn from move as Appendix B of Mhammedi and Cohan[^mhammedi2026] moves them. Every training episode starts in Blue's bedroom unless `--curriculum.demonstration` names a run, and every evaluation episode starts there whatever the training did. A run `docs/runs/` commits holds its record alone, so where `--curriculum.demonstration` names one, `squirtl train` follows its copy under `data/runs/`, fetching it there from the release attaching it where `data/runs/` holds none.

## The Segments

The demonstration splits into segments, each ending at the step whose press first sets one of the flags the reward pays, so on the way to the starter the walk to Oak, the walk into the lab, the wait for Oak to ask, and the choice of the starter each make a segment. Each segment draws its starts from a window of 25 steps reaching back from its latest start, which opens at the segment's end.

The demonstration plays to its last press whatever `--environment.max-episode-steps` holds, while every training episode still truncates after that many steps. A run therefore warns as it starts on each segment whose end the demonstration reaches only after more presses than that, because the segment's window reaches Blue's bedroom before it counts as solved, and an episode from there gets fewer steps than the demonstration took to reach that end.

## Moving a Window

An episode from a start succeeds once the reward for the flags it sets reaches what the demonstration earned for them from the same step to its segment's end, which ends the episode. Every 32 episodes from a window, the share that succeeded moves it:

- At 20% or more, the window moves back toward the bedroom by between a quarter and three quarters of its span, drawn uniformly, or of a longer scale where [`--curriculum.growth`](#growing-the-moves) sets one
- Below 20%, it moves forward by between half and all of its span

A segment counts as solved once its window has reached Blue's bedroom and 95% of the recent episodes from there succeed, after which no episode starts from it. An episode from a start also truncates after twice the moving average of the lengths of the episodes that succeeded, plus 500 steps.

The drawing below plays a run made up for it over the site's model of the walk to the starter, in which a seeded model of an agent improving with training decides whether each episode succeeds, so it shows how the windows move rather than how fast a real run moves them. The model sets the flag for following Oak in on the press that brings Blue to the table behind him, and the flag for Oak asking Blue to choose on the press of A or B that closes the last of the four text boxes Oak's speech shows there, as the game does. Each segment takes a lane, which holds one episode of the batch at its start.

## Shortening a Demonstration

A window moves back from each segment's end to Blue's bedroom, by 12.5 steps on average and 32 episodes at a time, so the steps a run trains for a segment ending at step *e* come to about 1.28*e*² + 16*e* when every move goes back and each episode takes as long as the demonstration does from its start. A demonstration's detours lengthen every segment after them, and the cost grows with the square of that length. Ecoffet et al.[^ecoffet2019] keep the shorter of two trajectories reaching one cell with the same score for the same reason, and report that robustification drops a demonstration's detours to dead ends.

For a short segment the estimate counts at least the first and last batches of 32 episodes. The first draws starts uniformly from the window at the segment's end, and the last starts every episode in the bedroom. A segment ending at step 0 takes just one batch of 32 presses. At step 1 the first batch averages 1.5 presses per episode and the last takes 2, giving 112 presses together.

`squirtl shorten` cuts each stretch between two steps of a search's demonstration that stand on the same square of the same map with the same flags set and no battle under way, taking the stretch from the first such step to the last one sharing its square. The game's random numbers read counters a cut advances, so a press after a cut can play another square, as where a wild battle starts at another step. The command then searches over presses, breadth first and through the battle where one starts, for a later step on the same square with the same flags, and drops the cut where `--bound` states are expanded before it finds one. It plays the result again from Blue's bedroom and refuses it unless it sets every flag in the same order and reaches the goal.

The shortened demonstration is a run of its own under `data/runs/`, whose record names the search it shortens and whose settings, the reward among them, are the search's. `--curriculum.demonstration` reads it and `squirtl watch` plays it as it plays any search. The command logs each segment's end before and after shortening, beside the steps the curriculum would train at the demonstration's pace.

The search run `20261114T150123.008714Z` reaches `EVENT_GOT_POKEDEX` in 10,429 presses and its shortened demonstration in 2,060. At that pace, their seven segments train about 213 million steps before shortening and 10.5 million after.

## Growing the Moves

A move back covers between a quarter and three quarters of a scale, the larger of `--curriculum.window` and `--curriculum.growth` times the steps between the window's latest start and its segment's end. At the default growth of 0 the scale is always the window, so each move goes back 6 to 19 steps whatever the segment's length. Above 0, a window that has covered enough of its segment moves by a share of what it has covered, as TCP's slow start adds a packet to its congestion window for each acknowledgment and so doubles that window each round trip[^jacobson1988]. At a growth of 1 the steps covered then grow by half with each move on average. The growth leaves a window's span and its moves forward as they are.

The table sets each segment's floor at a growth of 0 beside its floor at 1, for the search's demonstration and for the shortened one. A floor counts one batch of 32 episodes at each latest start the moves pass through, each episode running from its window's middle, whereas the estimate above runs it from the latest start. Each move goes back by half its scale, with no episode failing and no window moving forward, so a run trains about that many steps at least. Growth cuts the search's total from about 214 million steps to 2.4 million, and the shortened demonstration's from 10.8 million to 0.67 million.

| **Segment** | **Ends at Step** | **Floor at 0** | **Floor at 1** | **Ends Once Shortened** | **Shortened Floor at 0** | **Shortened Floor at 1** |
|---|---|---|---|---|---|---|
| 0 | 391 | 223,224 | 42,250 | 126 | 29,864 | 13,332 |
| 1 | 486 | 327,304 | 59,358 | 221 | 75,144 | 27,297 |
| 2 | 612 | 509,368 | 63,390 | 347 | 173,208 | 40,842 |
| 3 | 806 | 883,384 | 90,501 | 541 | 412,824 | 61,118 |
| 4 | 1,354 | 2,440,856 | 139,192 | 1,089 | 1,600,696 | 130,712 |
| 5 | 7,349 | 69,501,336 | 941,398 | 1,500 | 2,951,800 | 190,396 |
| 6 | 10,428 | 139,945,192 | 1,039,926 | 2,059 | 5,543,576 | 208,284 |

A floor leaves out the episodes that fail, and a longer move back may leave more of them failing. The default stays 0, since no training run compares a growth of 1 with 0.

## Playing Back a Start

`squirtl watch` plays an episode that started along a demonstration from the bedroom, playing the demonstration's presses up to its start before the episode's own, while the return it reports counts the episode's own steps alone.

## Settings

The table below is written from the help `squirtl train` prints for each `--curriculum.` setting, and `mise write` rewrites it.

<!-- settings:curriculum -->

| **Flag** | **Default** | **What It Sets** |
|---|---|---|
| `--curriculum.back` | `0.25, 0.75` | *The least and the most a window moves back, each a multiple of `window`, or of the longer scale `growth` sets, between which each move draws uniformly, whose default is the decrease multipliers of Mhammedi and Cohan's Table 8.* |
| `--curriculum.buffer` | `500` | *The steps an episode from a start takes beyond `multiplier` times the moving average of successful lengths before it truncates, whose default is the rollout length buffer of Mhammedi and Cohan's Table 8.* |
| `--curriculum.completion` | `0.95` | *The share of the recent episodes from a window reaching Blue's bedroom that have to succeed before its segment counts as solved, whose default is the completion threshold of Mhammedi and Cohan's Table 8.* |
| `--curriculum.demonstration` | `none` | *The directory of the run whose shortest episode reaching the goal each training episode starts along, a run ending its episodes at the same goal, or `None` to start every episode in Blue's bedroom.* |
| `--curriculum.forward` | `0.5, 1.0` | *The least and the most a window moves forward, each a multiple of `window`, between which each move draws uniformly, whose default is the increase multipliers of Mhammedi and Cohan's Table 8.* |
| `--curriculum.growth` | `0.0` | *The multiple of the presses between a window's latest start and its segment's end that a move back scales by where it exceeds `window`, as TCP's slow start in Jacobson 1988 grows its congestion window with the window it has, whose default of 0 keeps every move back a multiple of `window`.* |
| `--curriculum.multiplier` | `2.0` | *The multiple of the moving average of successful lengths an episode from a start takes before `buffer` and then truncates, whose default is the early termination multiplier of Mhammedi and Cohan's Table 8.* |
| `--curriculum.recent` | `32` | *The episodes from a window whose share of successes moves it, after which the count starts again, whose default is the minimum rollouts for an update of Mhammedi and Cohan's Table 8.* |
| `--curriculum.required` | `0.2` | *The share of the recent episodes from a window that have to succeed for it to move back, where a smaller share moves it forward, whose default is the required success rate of Mhammedi and Cohan's Table 8.* |
| `--curriculum.smoothing` | `0.9` | *The weight the moving average of successful lengths gives each new length, the smoothing constant of single exponential smoothing in section 6.4.3.1 of the NIST/SEMATECH e-Handbook of Statistical Methods, whose default is the smoothing factor of Mhammedi and Cohan's Table 8.* |
| `--curriculum.tolerance` | `0.0` | *The reward an episode from a start may fall short of the demonstration's from the same step and still succeed, whose default is the failure reward tolerance of Mhammedi and Cohan's Table 8.* |
| `--curriculum.window` | `25` | *The steps of the demonstration each segment's window spans back from its latest start, whose default is the start delta window of Mhammedi and Cohan's Table 8.* |

<!-- /settings:curriculum -->

[^salimans2018]: Salimans and Chen 2018. "Learning Montezuma's Revenge from a Single Demonstration." arXiv:1812.03381. <https://arxiv.org/abs/1812.03381>

[^mhammedi2026]: Mhammedi and Cohan 2026. "Decoupling Exploration and Policy Optimization: Uncertainty Guided Tree Search for Hard Exploration." arXiv:2603.22273v4. <https://arxiv.org/abs/2603.22273v4>

[^ecoffet2019]: Ecoffet et al. 2019. "Go-Explore: a New Approach for Hard-Exploration Problems." arXiv:1901.10995v4. <https://arxiv.org/abs/1901.10995v4>

[^jacobson1988]: Jacobson 1988. "Congestion Avoidance and Control." *Symposium Proceedings on Communications Architectures and Protocols*, SIGCOMM '88: 314–329. <https://doi.org/10.1145/52324.52356>
