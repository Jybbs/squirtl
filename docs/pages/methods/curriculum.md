# Curriculum

A run of PQN or PPO can learn the walk to its goal backward, starting its training episodes partway along a demonstration, the shortest episode of an earlier run that reached the same goal, such as the one a [search](./search.md) finds, and moving each start back toward Blue's bedroom as the agent succeeds from it. Salimans and Chen[^salimans2018] learn Montezuma's Revenge from a single demonstration this way, and the windows each start is drawn from move as Appendix B of Mhammedi and Cohan[^mhammedi2026] moves them. Every training episode starts in Blue's bedroom unless `--curriculum.demonstration` names a run, and every evaluation episode starts there whatever the training did. A run `docs/runs/` commits holds its record alone, so where `--curriculum.demonstration` names one, `squirtl train` follows its copy under `data/runs/`, fetching it there from the release attaching it where `data/runs/` holds none.

## The Segments

The demonstration splits into segments, each ending at the step whose press first sets one of the flags the reward pays, so on the way to the starter the walk to Oak, the walk into the lab, the wait for Oak to ask, and the choice of the starter each make a segment. Each segment draws its starts from a window of 25 steps reaching back from its latest start, which opens at the segment's end.

The demonstration plays to its last press whatever `--environment.max-episode-steps` holds, while every training episode still truncates after that many steps. A run therefore warns as it starts on each segment whose end the demonstration reaches only after more presses than that, because the segment's window reaches Blue's bedroom before it counts as solved, and an episode from there gets fewer steps than the demonstration took to reach that end.

## Moving a Window

An episode from a start succeeds once the reward for the flags it sets reaches what the demonstration earned for them from the same step to its segment's end, which ends the episode. Every 32 episodes from a window, the share that succeeded moves it:

- At 20% or more, the window moves back toward the bedroom by between a quarter and three quarters of its span, drawn uniformly
- Below 20%, it moves forward by between half and all of its span

A segment counts as solved once its window has reached Blue's bedroom and 95% of the recent episodes from there succeed, after which its window leaves the active starts. While any other segment remains unsolved, `--curriculum.replay` sets a share of training episodes drawn from the solved segments instead, each starting at a step that segment's windows covered and ending at its flag, following Florensa et al.[^florensa2017], defaulting to none. An episode from a start also truncates after twice the moving average of the lengths of the episodes that succeeded, plus 500 steps.

The drawing below plays a run made up for it over the site's model of the walk to the starter, in which a seeded model of an agent improving with training decides whether each episode succeeds, so it shows how the windows move rather than how fast a real run moves them. The model sets the flag for following Oak in on the press that brings Blue to the table behind him, and the flag for Oak asking Blue to choose on the press of A or B that closes the last of the four text boxes Oak's speech shows there, as the game does. Each segment takes a lane, which holds one episode of the batch at its start.

## Forgetting a Solved Segment

A solved segment's window leaves the active starts, so at the default `--curriculum.replay` of 0, while any other segment remains unsolved, a training episode starts on the walk that window covered only where an unsolved segment's window reaches it. Once every segment is solved, every training episode starts in Blue's bedroom. Florensa et al.[^florensa2017] add 100 earlier starts to the 200 new ones each iteration trains from, since the replay avoids catastrophic forgetting.

The five PQN curriculum runs under `docs/runs/`, none of which replays a solved segment, all lose flags that their earlier evaluation episodes set. Seeds 1, 3, 4, and 5 reach the starter in an evaluation and later lose it, whereas seed 2 never reaches it and loses the flags before it instead, which all 30 of its evaluation episodes set at 1 million steps and none at 1.5 million. From 1.5 million steps on, no seed reaches the starter in any evaluation episode, and from 1.75 million on, no evaluation episode sets any flag. The table counts, for each seed, the episodes of each evaluation's 30 that reach the starter.

| **Rounded Steps** | **Seed 1** | **Seed 2** | **Seed 3** | **Seed 4** | **Seed 5** |
|---|---|---|---|---|---|
| 250,000 | 0 | 0 | 0 | 0 | 0 |
| 500,000 | 0 | 0 | 0 | 7 | 0 |
| 750,000 | 15 | 0 | 11 | 13 | 13 |
| 1,000,000 | 0 | 0 | 3 | 10 | 8 |
| 1,250,000 | 0 | 0 | 4 | 0 | 0 |
| 1,500,000 | 0 | 0 | 0 | 0 | 0 |
| 1,750,000 | 0 | 0 | 0 | 0 | 0 |
| 2,000,000 | 0 | 0 | 0 | 0 | 0 |
| 2,250,000 | 0 | 0 | 0 | 0 | 0 |
| 2,500,000 | 0 | 0 | 0 | 0 | 0 |

## Shortening a Demonstration

A window moves back from each segment's end to Blue's bedroom, by 12.5 steps on average and 32 episodes at a time, so the steps a run trains for a segment ending at step *e* come to about 1.28*e*² + 16*e* when every move goes back and each episode takes as long as the demonstration does from its start. A demonstration's detours lengthen every segment after them, and the cost grows with the square of that length. Ecoffet et al.[^ecoffet2019] keep the shorter of two trajectories reaching one cell with the same score for the same reason, and report that robustification drops a demonstration's detours to dead ends.

For a short segment the estimate counts at least the first and last batches of 32 episodes. The first draws starts uniformly from the window at the segment's end, and the last starts every episode in the bedroom. A segment ending at step 0 takes just one batch of 32 presses. At step 1 the first batch averages 1.5 presses per episode and the last takes 2, giving 112 presses together.

`squirtl shorten` cuts each stretch between two steps of a search's demonstration that stand on the same square of the same map with the same flags set and no battle under way, taking the stretch from the first such step to the last one sharing its square. The game's random numbers read counters a cut advances, so a press after a cut can play another square, as where a wild battle starts at another step. The command then searches over presses, breadth first and through the battle where one starts, for a later step on the same square with the same flags, and drops the cut where `--bound` states are expanded before it finds one. It plays the result again from Blue's bedroom and refuses it unless it sets every flag in the same order and reaches the goal.

The shortened demonstration is a run of its own under `data/runs/`, whose record names the search it shortens and whose settings, the reward among them, are the search's. `--curriculum.demonstration` reads it and `squirtl watch` plays it as it plays any search. The command logs each segment's end before and after shortening, beside the steps the curriculum would train at the demonstration's pace.

The search run `20261114T150123.008714Z` reaches `EVENT_GOT_POKEDEX` in 10,429 presses and its shortened demonstration in 2,060. The seven segments of each end at the steps below, which at that pace train about 213 million steps before shortening and 10.5 million after.

| **Segment** | **Ends at Step** | **Steps Trained** | **Ends Once Shortened** | **Steps Trained Once Shortened** |
|---|---|---|---|---|
| 0 | 391 | 201,944 | 126 | 22,337 |
| 1 | 486 | 310,107 | 221 | 66,052 |
| 2 | 612 | 489,208 | 347 | 159,676 |
| 3 | 806 | 844,430 | 541 | 383,288 |
| 4 | 1,354 | 2,368,308 | 1,089 | 1,535,403 |
| 5 | 7,349 | 69,247,569 | 1,500 | 2,904,000 |
| 6 | 10,428 | 139,358,124 | 2,059 | 5,459,480 |

## Playing Back a Start

`squirtl watch` plays an episode that started along a demonstration from the bedroom, playing the demonstration's presses up to its start before the episode's own, while the return it reports counts the episode's own steps alone.

## Settings

The table below is written from the help `squirtl train` prints for each `--curriculum.` setting, and `mise write` rewrites it.

<!-- settings:curriculum -->

| **Flag** | **Default** | **What It Sets** |
|---|---|---|
| `--curriculum.back` | `0.25, 0.75` | *The least and the most a window moves back, each a multiple of `window`, between which each move draws uniformly, whose default is the decrease multipliers of Mhammedi and Cohan's Table 8.* |
| `--curriculum.buffer` | `500` | *The steps an episode from a start takes beyond `multiplier` times the moving average of successful lengths before it truncates, whose default is the rollout length buffer of Mhammedi and Cohan's Table 8.* |
| `--curriculum.completion` | `0.95` | *The share of the recent episodes from a window reaching Blue's bedroom that have to succeed before its segment counts as solved, whose default is the completion threshold of Mhammedi and Cohan's Table 8.* |
| `--curriculum.demonstration` | `none` | *The directory of the run whose shortest episode reaching the goal each training episode starts along, a run ending its episodes at the same goal, or `None` to start every episode in Blue's bedroom.* |
| `--curriculum.forward` | `0.5, 1.0` | *The least and the most a window moves forward, each a multiple of `window`, between which each move draws uniformly, whose default is the increase multipliers of Mhammedi and Cohan's Table 8.* |
| `--curriculum.multiplier` | `2.0` | *The multiple of the moving average of successful lengths an episode from a start takes before `buffer` and then truncates, whose default is the early termination multiplier of Mhammedi and Cohan's Table 8.* |
| `--curriculum.recent` | `32` | *The episodes from a window whose share of successes moves it, after which the count starts again, whose default is the minimum rollouts for an update of Mhammedi and Cohan's Table 8.* |
| `--curriculum.replay` | `0.0` | *The share of training episodes drawn from the solved segments while any segment remains unsolved, each starting at a step that segment's windows covered and ending at that segment's flag, whose default draws none.* |
| `--curriculum.required` | `0.2` | *The share of the recent episodes from a window that have to succeed for it to move back, where a smaller share moves it forward, whose default is the required success rate of Mhammedi and Cohan's Table 8.* |
| `--curriculum.smoothing` | `0.9` | *The weight the moving average of successful lengths gives each new length, the smoothing constant of single exponential smoothing in section 6.4.3.1 of the NIST/SEMATECH e-Handbook of Statistical Methods, whose default is the smoothing factor of Mhammedi and Cohan's Table 8.* |
| `--curriculum.tolerance` | `0.0` | *The reward an episode from a start may fall short of the demonstration's from the same step and still succeed, whose default is the failure reward tolerance of Mhammedi and Cohan's Table 8.* |
| `--curriculum.window` | `25` | *The steps of the demonstration each segment's window spans back from its latest start, whose default is the start delta window of Mhammedi and Cohan's Table 8.* |

<!-- /settings:curriculum -->

[^salimans2018]: Salimans and Chen 2018. "Learning Montezuma's Revenge from a Single Demonstration." arXiv:1812.03381. <https://arxiv.org/abs/1812.03381>

[^mhammedi2026]: Mhammedi and Cohan 2026. "Decoupling Exploration and Policy Optimization: Uncertainty Guided Tree Search for Hard Exploration." arXiv:2603.22273v4. <https://arxiv.org/abs/2603.22273v4>

[^florensa2017]: Florensa et al. 2017. "Reverse Curriculum Generation for Reinforcement Learning." *Proceedings of the 1st Annual Conference on Robot Learning*, PMLR 78: 482–495. <https://proceedings.mlr.press/v78/florensa17a.html>

[^ecoffet2019]: Ecoffet et al. 2019. "Go-Explore: a New Approach for Hard-Exploration Problems." arXiv:1901.10995v4. <https://arxiv.org/abs/1901.10995v4>
