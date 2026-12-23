<!-- help -->

# `squirtl search`

Searches for a path from Blue's bedroom to `--environment.goal` over saved states, across `--search.workers` processes, ending once a particle sets the goal or the presses reach the run's `--steps`, logging a line per iteration above a progress bar.

The run writes its record, a line per iteration, and a checkpoint into a directory of its own under `data/runs/`, which the command prints once the search ends, and the path to the goal, once it finds one, as an episode reaching it, which `squirtl watch` plays and `--curriculum.demonstration` reads. An interrupt, a termination signal, or `squirtl stop` ends the search at the end of its iteration with a checkpoint and exits 0, and a second interrupt ends it at once on the last checkpoint and exits 130.

A search that wins saves the winner's presses as `winner.json` before it replays them into the episode. If an interruption separates that win from its episode or its checkpoint, `--resume` keeps the episode in the original directory or replays the saved winner there once, without another search iteration.

Each of these exits 1 before any directory is made:

- A `--resume` directory holding no checkpoint, saved winner, or demonstration
- A `--resume` directory holding a training run
- A search that ended at its steps, or whose checkpoint holds the win beside its episode
- A checkpoint damaged or differing from the search the settings build
- A console differing from the one the search recorded
- An iteration log ending short of that checkpoint
- A cartridge the emulator refuses
- A working directory no git clone holds

```console
squirtl search [OPTIONS]
```

<!-- /help -->

A search starts every particle on the state Blue's bedroom leaves, presses each rollout from a node it saved, and keeps the path of the particle reaching the most reward. A particle's reward is what training would pay the presses of its path from the bedroom, each new square and each flag at the `--reward` settings, and a group ranks its particles on that reward and then on the uncertainty of their frames, as Mhammedi and Cohan's Algorithms 1 and 2 rank them[^mhammedi2026]. The [Search](../methods/search.md) page plays a small search copy by copy. A rollout stops at the press setting a flag and plays on past a new square. Once a particle sets the goal, the path of the highest-ranked particle holding it becomes the one episode in the search's `episodes.jsonl`, so `squirtl watch` plays it and `--curriculum.demonstration` takes the directory as a demonstration.

<!-- settings -->

## Settings

| **Flag** | **Default** | **What It Sets** |
|---|---|---|
| `--resume` | `none` | *The directory of a stopped search to continue from its last checkpoint, under the settings that search recorded.* |
| `--agent.algorithm` | `dqn` | *The agent the run trains, the deep Q-network, PQN, or PPO.* |
| `--agent.batch-size` | `32` | *The transitions each update of the deep Q-network draws from replay memory, whose default follows Mnih et al.* |
| `--agent.capacity` | `100000` | *The slots the deep Q-network's replay memory holds before overwriting the oldest, four per reset observation and one per step, whose default takes 607 MB for a 72 by 80 frame, a 48 by 48 grid, and a flag for each member of `Event`, the grid and the flags packed eight cells to a byte.* |
| `--agent.device` | *the machine's* | *The device every network and batch sit on, which defaults to the accelerator torch reports and to the CPU where it reports none.* |
| `--agent.discount` | `0.997` | *The discount on the value of the state each step reaches, whose default is the one Pleines et al. settle on for this game after tuning over 0.99, 0.997, 0.999, and 0.9995.* |
| `--agent.double-q` | `true` | *Whether the deep Q-network's online network chooses the action at the state each step reaches and the target network values it, as van Hasselt et al.'s Double DQN does, where otherwise the target network does both, as Mnih et al.'s deep Q-network does.* |
| `--agent.environments` | `8` | *The environments PQN and PPO collect each rollout across in parallel, each in a worker process of its own, whose default suits the ten-core machine the runs train on, where both agents step more slowly across 4 and PQN across 6, while neither steps measurably faster across 10 or 12.* |
| `--agent.epsilon-end` | `0.01` | *The deep Q-network's chance of a random action once exploration has annealed, whose default follows CleanRL's `dqn_atari.py`.* |
| `--agent.epsilon-start` | `1.0` | *The deep Q-network's chance of a random action at the run's first step, whose default follows CleanRL's `dqn_atari.py`.* |
| `--agent.exploration-fraction` | `0.1` | *The share of the run's steps over which the deep Q-network's chance of a random action falls linearly from `epsilon_start` to `epsilon_end`, whose default follows CleanRL's `dqn_atari.py`.* |
| `--agent.learning-rate` | `0.0001` | *The step size Adam takes on every update of the deep Q-network, held constant across the run, whose default follows CleanRL's `dqn_atari.py`.* |
| `--agent.max-concurrency` | `none` | *The most of PQN's and PPO's environments that step at once, which `AsyncVectorEnv` caps through a semaphore its workers share, or `None` for no cap, whose default leaves them uncapped, since a cap of 4, 6, or 8 gives PPO no consistent gain in steps per second on the ten-core machine the runs train on.* |
| `--agent.max-grad-norm` | `10.0` | *The norm each update of the deep Q-network clips its gradient to, whose default follows Stable-Baselines3's DQN.* |
| `--agent.ppo.clip-range` | `0.2` | *The distance from 1 at which each update clips the ratio of the new policy's probability of an action to the old one's, and from the old value at which it clips the new value, whose default is the clip range Pleines et al. train with on Pokémon Red.* |
| `--agent.ppo.epochs` | `3` | *The passes each update takes over the rollout, whose default is the epochs Pleines et al. train with.* |
| `--agent.ppo.learning-rate` | `0.0003` | *The step size AdamW takes on every minibatch, held constant across the run, whose default is the learning rate Pleines et al. train with.* |
| `--agent.ppo.max-grad-norm` | `0.5` | *The norm each minibatch's gradient is clipped to, whose default is the maximum gradient norm Pleines et al. train with.* |
| `--agent.ppo.minibatches` | `8` | *The minibatches each epoch splits the rollout into, whose default is the count Pleines et al. train with.* |
| `--agent.ppo.rollout-steps` | `2048` | *The steps each environment takes in a rollout, which each update then reads whole, whose default is the horizon Section III-B of Pleines et al. reports as more effective than horizons of 512 or 1024 steps.* |
| `--agent.ppo.trace-decay` | `0.95` | *The λ that weights each generalized advantage estimate of Schulman et al., whose default is the one Pleines et al. train with.* |
| `--agent.ppo.value-coefficient` | `0.5` | *The weight of the value's loss beside the clipped objective, whose default is the coefficient Pleines et al. train with.* |
| `--agent.pqn.epochs` | `2` | *The passes each update takes over the rollout, whose default is the epochs of Gallici et al.'s Atari settings.* |
| `--agent.pqn.epsilon-end` | `0.001` | *The chance of a random action once exploration has annealed, whose default is the one Gallici et al.'s Atari settings finish at.* |
| `--agent.pqn.epsilon-start` | `1.0` | *The chance of a random action at the run's first step, whose default is the one Gallici et al.'s Atari settings start at.* |
| `--agent.pqn.exploration-fraction` | `0.1` | *The share of the run's steps over which the chance of a random action falls linearly from `epsilon_start` to `epsilon_end`, whose default is the decay of Gallici et al.'s Atari settings.* |
| `--agent.pqn.learning-rate` | `0.00025` | *The step size RAdam takes on every minibatch, held constant across the run, whose default is the learning rate of Gallici et al.'s Atari settings.* |
| `--agent.pqn.max-grad-norm` | `10.0` | *The norm each minibatch's gradient is clipped to, whose default is the maximum gradient norm of Gallici et al.'s Atari settings.* |
| `--agent.pqn.minibatches` | `32` | *The minibatches each epoch splits the rollout into, whose default is the count of Gallici et al.'s Atari settings.* |
| `--agent.pqn.rollout-steps` | `512` | *The steps each environment takes in a rollout, which each update then reads whole, whose default gives 8 environments the 4,096 samples of Gallici et al.'s Atari settings, their 128 environments of 32 steps.* |
| `--agent.pqn.trace-decay` | `0.65` | *The λ that weights each λ-return the network's values are trained toward, whose default is the one of Gallici et al.'s Atari settings.* |
| `--agent.sync-steps` | `1000` | *The environment steps between two copies of the deep Q-network's online network into its target network, whose default follows CleanRL's `dqn_atari.py`.* |
| `--agent.threads` | `none` | *The threads PyTorch spreads each operation on the CPU across, set for the agent's whole process through `torch.set_num_threads` before its networks are built, whose default leaves the count PyTorch chooses.* |
| `--agent.update-steps` | `4` | *The environment steps between two updates of the deep Q-network, whose default is the update frequency Mnih et al. set.* |
| `--agent.warmup-steps` | `50000` | *The environment steps whose transitions the deep Q-network's replay memory gathers before its first update, no fewer than `batch_size`, whose default is the replay start size Mnih et al. set.* |
| `--checkpoint-steps` | `250000` | *The environment steps between checkpoints. A training run writes each at the first episode end, or the end of a rollout's update for PQN and PPO, reaching a multiple of them, and a search at the first iteration end reaching one. The default is the 250,000 steps of each iteration Dopamine's DQN checkpoints after.* |
| `--emulator.cartridge` | `data/rom.gb` | *The file holding the user's own ROM of the English Pokémon Blue, refused unless its SHA-1 is the one pret/pokered lists.* |
| `--emulator.hold` | `2` | *The frames a press holds its button down, since pret/pokered's `OverworldLoop` calls `DelayFrame` twice before each `JoypadOverworld`, so the overworld reads the joypad every second frame and misses a press held for one frame that falls between two reads.* |
| `--emulator.open-window` | `false` | *Whether PyBoy draws the last frame of each step in an SDL2 window, pacing the steps at sixty a second, where otherwise a run draws nothing and advances as fast as the machine allows.* |
| `--environment.bedroom-buffer` | `2000` | *The steps a training episode from Blue's bedroom takes beyond `bedroom_multiplier` times the moving average of the lengths of the bedroom episodes that reached the goal before it truncates, which PQN and PPO apply once a bedroom episode has reached the goal and an evaluation never applies. Over five recorded runs, the default of 2,000 steps cuts short 13 to 30 successes of each, where 500 steps cut short 91 to 136.* |
| `--environment.bedroom-multiplier` | `2.0` | *The multiple of the moving average of the lengths of the bedroom episodes that reached the goal a training episode from Blue's bedroom takes before `bedroom_buffer` and then truncates, whose default is the early termination multiplier of Mhammedi and Cohan's Table 8.* |
| `--environment.bedroom-smoothing` | `0.9` | *The weight the moving average of the lengths of the bedroom episodes that reached the goal gives each new length, whose default is the smoothing factor of Mhammedi and Cohan's Table 8.* |
| `--environment.buttons-only` | `false` | *Whether each step chooses among the six buttons alone, dropping the no press that otherwise stands as action 0 before A, B, and the four directions. By default the no press stays, so every run and checkpoint recorded before the setting loads and plays as it did.* |
| `--environment.frame-shape` | `72, 80` | *The height and width in pixels each frame shrinks to, each dividing the screen's own, whose default is the half-resolution grayscale screen Pleines et al. observe.* |
| `--environment.frame-stack` | `4` | *The frames each observation stacks, the newest last, whose default follows Mnih et al.* |
| `--environment.frames-per-step` | `17` | *The frames a step advances from its press, by default the fewest under which a direction pressed on open ground moves the player one square whichever frame the press lands on.* |
| `--environment.goal` | `event-got-starter` | *The flag whose first setting ends an episode, each flag `Event` declares before it paying the milestone, whose default is the starter and whose farthest is the Pokédex, since the old man lying across Viridian City's road north turns Blue back until `EVENT_GOT_POKEDEX` is set, as pret/pokered's `scripts/ViridianCity.asm` holds.* |
| `--environment.grid-size` | `48` | *The side in squares of the grid of reached positions centered on the player, by default one square per cell of the 48 by 48 crop Pleines et al. observe.* |
| `--environment.max-episode-steps` | `10240` | *The steps after which `TimeLimit` truncates an episode, by default the budget Pleines et al. start each episode with.* |
| `--reward.goal` | `0.35` | *The reward the step first setting the run's goal earns, which has to be the largest term.* |
| `--reward.milestone` | `0.1` | *The reward a step earns for each flag on the way to the goal it first sets.* |
| `--reward.novelty` | `0.00025` | *The reward a step earns for reaching a position the episode has not reached before, whose default is a 400th of the default milestone, the ratio Pleines et al. pay one new coordinate against one completed event.* |
| `--search.batch-size` | `128` | *The frame stacks each update of the predictor draws, whose default follows Mhammedi and Cohan's Appendix A.3.* |
| `--search.capacity` | `512000` | *The frames replay memory holds for the predictor, one per slot, about 2.95 GB at the default frame shape, whose default is the 512,000 entries of Mhammedi and Cohan's Appendix A.3, each an observation there and a frame here, so a stored start stack takes four.* |
| `--search.epsilon` | `0.2` | *The chance a press takes a random action in place of the one its rollout holds, whose default follows Mhammedi and Cohan's Appendix A.2.* |
| `--search.groups` | `4` | *The groups of particles the search evolves, Mhammedi and Cohan's M.* |
| `--search.inner-steps` | `5, 15` | *The fewest and the most presses of one rollout, Mhammedi and Cohan's range of T.* |
| `--search.learning-rate` | `0.0003` | *The step size Adam takes on the predictor, whose default follows Mhammedi and Cohan's Appendix A.3.* |
| `--search.outer-steps` | `10, 20` | *The fewest and the most rollouts each particle plays in one iteration, Mhammedi and Cohan's range of K.* |
| `--search.particles` | `32` | *The particles each group holds, Mhammedi and Cohan's N.* |
| `--search.rollback` | `1, 3` | *The fewest and the most generations a particle moves up the tree once every particle of its group is dead, Mhammedi and Cohan's range of k.* |
| `--search.update-steps` | `44` | *The presses between updates of the predictor, whose default is the ratio of Mhammedi and Cohan's Table 6, 2.28 million updates over 400 million frames at their action repeat of 4.* |
| `--search.workers` | *the machine's* | *The worker processes the rollouts run across, which defaults to the CPUs the process may use.* |
| `--seed` | `1` | *The seed every random draw in the run derives from, whose default follows CleanRL's `dqn_atari.py`.* |
| `--steps` | `2500000` | *The environment steps the run takes, a run of PQN or PPO going on to the end of the rollout that reaches them, whose default is ten of the 250,000-step iterations Dopamine's DQN evaluates after.* |

<!-- /settings -->

[^mhammedi2026]: Mhammedi and Cohan 2026. "Decoupling Exploration and Policy Optimization: Uncertainty Guided Tree Search for Hard Exploration." arXiv:2603.22273v4. <https://arxiv.org/abs/2603.22273v4>
