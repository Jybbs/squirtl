# Evaluation

An evaluation plays a trained agent's episodes from Blue's bedroom beside the same count of episodes of random presses under the same seeds, so a comparison sets the agent against what pressing at random reaches with the same draws of the game's randomness. A run plays one every 250,000 steps, and `squirtl evaluate` plays one at a run's last checkpoint.

## The Episodes

Each evaluation plays 30 episodes of each player, the count Mnih et al.[^mnih2015] evaluate over. The deep Q-network and PQN choose a random press with probability 0.05 at each step, the epsilon Mnih et al. evaluate at, since each acts through its highest-valued press and holds no distribution to sample from. PPO samples each press from its policy, as Schulman et al.[^schulman2017] score PPO on the episodes its training samples, and plays the same episodes again under the same seeds taking its most likely press at every step, as Mhammedi and Cohan[^mhammedi2026] play it in the evaluation rollouts that choose their best checkpoint. Every comparison reads the sampled episodes, and [The Most Likely Press](../results/most-likely.md) sets beside each PPO seed's count of them reaching the goal its count at the most likely press. Random presses choose uniformly among the seven presses at every step. Each random draw of an episode comes from a generator seeded for that episode's number, so an evaluation plays press for press alike however many environments run it.

## The Measures

Each evaluation averages over each player's episodes the share reaching the run's goal, the steps the episodes reaching it took, the positions reached, the return, and each term's part of that return. Across runs, each measure is reported as its interquartile mean, the mean of the runs left once a quarter is cut from each end, with its 95% percentile bootstrap interval and the count of runs behind it, as Agarwal et al.[^agarwal2021] aggregate a handful of runs. The comparison of one agent against random presses, or against another agent, is the probability that a run of the first beats a run of the second on mean return, which the Mann-Whitney statistic over every pair of runs estimates.

## Early Evaluations

Whether an early evaluation ranks a group's seeds as their last does at 2.5 million steps is read from the 20 PQN and PPO runs `docs/runs/` lists, which are four groups of five seeds, each agent trained with the curriculum and in the bedroom alone. The evaluations are committed there, and the training episodes are in the `episodes.jsonl` of each run [a release attaches](#the-released-runs). Each run's ten evaluations fall at the first update past each multiple of 250,000 steps, and a step below names that multiple.

Six signals are ranked against the return of the last evaluation. The first is the latest evaluation's return, and the others average the episodes training had played by that step, being the novelty each paid, its length, its return, its loss, and PPO's entropy. Each of those five is also averaged over only the episodes since the previous evaluation, the first window holding every episode before the first evaluation, so the first step's windowed signal equals its signal from the start. The logs of these runs hold no step for an episode's end, so an episode counts as played by an evaluation where its length and the lengths logged before it total no more than the evaluation's step. Each run plays eight environments at once, so some of the episodes counted ended after that evaluation. A loss is PQN's own and, for PPO, the sum of its policy loss and its value loss. Within each group the five seeds are ranked on a signal and on the last return, ties taking their average rank, and the 20 pairs of ranks pool into one Spearman correlation, 10 pairs for the entropy, which only PPO holds. Its permutation p-value is the share of reassignments of the last ranks within each group that correlate at least as far from zero as the observed ranks do, the observed reassignment included. The first table's p-values come from 1,000,000 reassignments drawn from seed 207, and the second's from every reassignment. The 99 tests, six signals at nine steps and the five training signals again over their windows at nine steps, take a Bonferroni correction, so a correlation holds where its p-value falls below 0.05 divided by 99, which is 0.00051. The first window repeats its signal's first test and counts anyway.

| **Step** | **Evaluation Return** | **Novelty** | **Length** | **Training Return** | **Loss** | **Entropy** |
|---|---|---|---|---|---|---|
| 250,000 | −0.23 (0.387) | −0.18 (0.506) | −0.18 (0.505) | +0.35 (0.169) | +0.28 (0.286) | −0.20 (0.641) |
| 500,000 | +0.26 (0.314) | +0.16 (0.543) | +0.23 (0.387) | −0.10 (0.710) | +0.33 (0.204) | +0.10 (0.842) |
| 750,000 | +0.47 (0.066) | +0.16 (0.543) | +0.13 (0.639) | −0.15 (0.570) | +0.18 (0.505) | −0.10 (0.842) |
| 1,000,000 | +0.47 (0.066) | +0.42 (0.104) | +0.18 (0.504) | +0.00 (1.000) | +0.18 (0.505) | −0.10 (0.841) |
| 1,250,000 | +0.44 (0.080) | +0.36 (0.157) | +0.08 (0.785) | −0.13 (0.638) | +0.28 (0.286) | −0.25 (0.543) |
| 1,500,000 | +0.19 (0.473) | +0.48 (0.057) | +0.10 (0.711) | −0.13 (0.639) | +0.18 (0.506) | −0.05 (0.942) |
| 1,750,000 | +0.59 (0.016) | +0.64 (0.008) | +0.18 (0.506) | −0.23 (0.387) | +0.26 (0.315) | −0.15 (0.736) |
| 2,000,000 | +0.16 (0.542) | +0.64 (0.008) | +0.13 (0.639) | −0.15 (0.570) | +0.06 (0.830) | −0.05 (0.942) |
| 2,250,000 | +0.49 (0.049) | +0.64 (0.008) | +0.10 (0.710) | −0.13 (0.639) | +0.11 (0.681) | −0.40 (0.311) |

*(Each cell holds the correlation with its permutation p-value beside it in parentheses.)* Averaged from the start of training, no correlation holds after the correction, since the smallest p-value, 0.008 for the novelty at 1,750,000 steps, is 0.81 once multiplied by 99.

Averaged over the episodes since the previous evaluation instead, the five training signals correlate as follows.

| **Step** | **Novelty** | **Length** | **Training Return** | **Loss** | **Entropy** |
|---|---|---|---|---|---|
| 250,000 | −0.18 (0.505) | −0.18 (0.505) | +0.35 (0.170) | +0.28 (0.286) | −0.20 (0.640) |
| 500,000 | −0.18 (0.505) | +0.58 (0.019) | −0.50 (0.044) | −0.18 (0.505) | +0.15 (0.735) |
| 750,000 | +0.19 (0.479) | +0.06 (0.867) | −0.20 (0.444) | +0.29 (0.268) | −0.10 (0.842) |
| 1,000,000 | +0.47 (0.066) | +0.26 (0.340) | +0.24 (0.365) | +0.62 (0.012) | +0.05 (0.942) |
| 1,250,000 | +0.36 (0.157) | +0.17 (0.540) | +0.00 (1.000) | +0.04 (0.906) | −0.10 (0.842) |
| 1,500,000 | +0.79 (0.0005) | +0.46 (0.073) | +0.14 (0.610) | −0.21 (0.420) | +0.20 (0.640) |
| 1,750,000 | +0.52 (0.040) | +0.15 (0.617) | +0.14 (0.610) | +0.03 (0.938) | +0.30 (0.462) |
| 2,000,000 | +0.72 (0.0022) | +0.06 (0.867) | +0.28 (0.270) | −0.14 (0.610) | −0.05 (0.942) |
| 2,250,000 | +0.38 (0.139) | −0.12 (0.697) | +0.53 (0.033) | −0.21 (0.420) | −0.25 (0.544) |

One correlation holds, the novelty at 1,500,000 steps, which is +0.79 with an exact p-value of 0.00050, or 0.0496 once multiplied by 99. Where a signal ties no seeds, it is the smallest correlation over the four groups whose p-value falls below 0.00051. The next smallest p-value, 0.0022 for the novelty at 2,000,000 steps, is 0.22 once multiplied. The result is borderline, since exchanging the novelty of two seeds next to each other in rank within one group raises the p-value past 0.00051 in 11 of the 16 exchanges. It also depends on the rule counting episodes above, and averaging only the episodes that had ended by the evaluation could change whether it holds.

Successive halving, which Li et al.[^li2018] define as dropping the worst half at each rung, replays on the recorded evaluations with rungs at 250,000, 500,000, and 1,000,000 steps. At each rung a group keeps the half of its seeds with the highest latest evaluation return, rounded up where Li et al. round down, so five seeds fall to three, two, and one, and the last seed trains on to 2.5 million steps. It spends 36% of the five seeds' steps. The seed it keeps takes the first, third, third, and fifth rank of five by last return in the four groups, which is 3.0 on average, the rank a seed drawn at random takes. The curriculum's mean return less the bedroom's, read from the two survivors, is +0.0048 in PQN, where the best seed of each group gives −0.0010, and +0.0003 in PPO, where the five seeds' means give −0.0041.

Five seeds per group bound how small a correlation these tests can tell from none. Where a signal ties no seeds, the pooled correlation over four groups must reach 0.50 in either direction for its p-value to fall below 0.05 and 0.79 to clear the correction, and over PPO's two groups it must reach 0.75 and 1.00. A run's ranking is therefore read from its last evaluation alone.

## Comparing Two Settings

Two settings are compared on the presses of a search, or the steps of a training run, each seed took to set a flag, read as a censored time where the seed never sets it, at the presses a search ended at or the step at which a training run's last recorded episode ended. A setting's Kaplan-Meier estimate[^kaplan1958] is the share of its seeds holding the flag by each count, with its median where half of the seeds set it. The probability that a seed of one setting sets the flag sooner than a seed of the other counts a pair that censoring leaves unordered as a tie, as Gehan[^gehan1965] orders censored pairs, and its one-sided p-value is the share of divisions of the pooled seeds between the two settings, the observed one included, whose probability is at least the observed one. Each line of a search's `iterations.jsonl` holds the presses its rollouts had taken when one first set each flag, from which a seed's time to that flag is read. Each line of a training run's `episodes.jsonl` holds the steps the run had taken when the episode ended, so a flag's time is counted back from there by the episode's later steps, each as many of the run's steps as it has environments. An episode the run's end cuts short records no line, leaving a flag set in that episode alone unread. A run recorded without these counts, as those of release 0.2.0 are, takes no comparison. A new setting is kept only at a p-value of 0.05 or less on the flag compared, and otherwise its seeds do not tell it from the default.

Over five seeds per setting, 252 divisions are possible. Where no pair ties, the p-value falls to 0.05 or below only where one setting sets the flag sooner in at least 21 of the 25 pairs, which is 12 of 252 divisions, 0.048, whereas 20 pairs leave 19 of 252, 0.075. A signed-rank test on five paired seeds cannot fall below a two-sided 0.0625.

## The Released Runs

A release may attach the runs the [Results](../results/index.md) section measures, each holding its settings, its recorded episodes, and the weights of its last checkpoint, with no optimizer state and no replay memory. A search committed beside them is attached as a demonstration, holding its settings and the episode reaching the goal with no checkpoint, so `squirtl watch` plays it and no selection of the trained runs matches it. On a release that attaches them, `squirtl fetch` unpacks its runs under `data/runs/`, and `squirtl evaluate --release <tag>` measures again the runs `--agent`, `--start`, and `--seed` select, or every seed of the recommended run's agent and start without them, on a cartridge at `data/rom.gb`, refusing one whose intro leaves the console in another state than the run recorded. A fetched run holds no evaluation, so every episode plays afresh.

## Settings

The table below is written from the help `squirtl train` prints for each `--evaluation.` setting, and `mise write` rewrites it.

<!-- settings:evaluation -->

| **Flag** | **Default** | **What It Sets** |
|---|---|---|
| `--evaluation.environments` | *the machine's* | *The environments an evaluation plays its episodes across in parallel, each in a worker process of its own, which defaults to the CPUs the process may use.* |
| `--evaluation.episodes` | `30` | *The episodes each evaluation plays of the agent and of the random baseline, whose default follows Mnih et al.* |
| `--evaluation.epsilon` | `0.05` | *The chance of a random action at each step of an evaluation episode of the deep Q-network or of PQN, whose default follows Mnih et al. PPO samples each action from its policy and plays the same episodes again taking its most likely action at every step.* |

<!-- /settings:evaluation -->

[^mnih2015]: Mnih et al. 2015. "Human-level control through deep reinforcement learning." *Nature* 518(7540): 529–533. <https://doi.org/10.1038/nature14236>

[^schulman2017]: Schulman et al. 2017. "Proximal Policy Optimization Algorithms." arXiv:1707.06347. <https://arxiv.org/abs/1707.06347>

[^mhammedi2026]: Mhammedi and Cohan 2026. "Decoupling Exploration and Policy Optimization: Uncertainty Guided Tree Search for Hard Exploration." arXiv:2603.22273v4. <https://arxiv.org/abs/2603.22273v4>

[^agarwal2021]: Agarwal et al. 2021. "Deep Reinforcement Learning at the Edge of the Statistical Precipice." *Advances in Neural Information Processing Systems* 34: 29304–29320. <https://proceedings.neurips.cc/paper/2021/hash/f514cec81cb148559cf475e7426eed5e-Abstract.html>

[^li2018]: Li et al. 2018. "Hyperband: A Novel Bandit-Based Approach to Hyperparameter Optimization." *Journal of Machine Learning Research* 18(185): 1–52. <https://jmlr.org/papers/v18/16-558.html>

[^kaplan1958]: Kaplan and Meier 1958. "Nonparametric Estimation from Incomplete Observations." *Journal of the American Statistical Association* 53(282): 457–481. <https://doi.org/10.1080/01621459.1958.10501452>

[^gehan1965]: Gehan 1965. "A Generalized Wilcoxon Test for Comparing Arbitrarily Singly-Censored Samples." *Biometrika* 52(1–2): 203–224. <https://doi.org/10.1093/biomet/52.1-2.203>
