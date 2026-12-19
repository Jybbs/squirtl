# Environment

The environment is the game from Blue's bedroom to the run's goal as a [Gymnasium](https://gymnasium.farama.org/) `Env`, run on the [PyBoy](https://docs.pyboy.dk/) emulator over the user's own ROM. Before the first step of a run, it plays through the intro, choosing BLUE and RED on the naming screens, and saves the state Blue's bedroom opens on. Each episode resets to that state and writes a value its seed draws into the divider register `DIV`, which pret/pokered's `Random_` in `engine/math/random.asm` reads, so episodes under different seeds meet different draws of the game's randomness.

## A Step

Each step makes one press and advances the game 19 frames, about 0.32 seconds of play at the Game Boy's 59.7 frames a second. A press holds its button down for the first 4 of those frames. Because [pret/pokered](https://github.com/pret/pokered)'s `OverworldLoop` in `home/overworld.asm` calls `DelayFrame` twice before each `JoypadOverworld`, the overworld reads the joypad every second frame: a two-frame hold spans one read, so a direction Blue is not facing only turns him in place, whereas a four-frame hold spans two reads, turning him on the first and starting his 16-frame walk on the second. One direction press on open ground therefore moves Blue one square whichever way he faced, as Pleines et al.[^pleines2025] hold each press 8 frames in a 24-frame step and as Kalyanakrishnan et al.[^kalyanakrishnan2021] analyze action repetition as trading a task-dependent price of inertia for a shorter decision horizon.

Nineteen is the fewest frames under which a direction pressed on open ground completes both the two-frame turn pass and the 16-frame walk whichever frame the press lands on, leaving Blue ready for the next press to move him again. A direction into a wall, a sign, or a person still only turns him in place, and a press of A or B still counts once at a prompt or menu because `JoypadLowSensitivity` in `home/joypad2.asm` repeats a held button only after 30 frames.

## The Presses

The agent chooses among seven actions each step, no press, A, B, and the four directions, since no step on the way to the Pokédex takes START or SELECT.

## What the Agent Sees

The agent never reads where Blue stands. Each observation holds three entries:

- The last four frames of the screen in gray, each shrunk to 72 by 80 pixels by averaging the block of pixels each cell covers, the half-resolution screen Pleines et al. observe
- A grid of 48 by 48 squares centered on Blue, marking each square of the current map the episode has reached, the crop Pleines et al. observe
- A flag for each event `Event` declares, from Oak appearing in Pallet Town to the Pokédex, set once the game sets it

## The End of an Episode

An episode terminates on the step first setting the run's `--environment.goal`, by default once Blue receives his starter, and it truncates after 10,240 steps, the budget Pleines et al. start each episode with. A truncated episode never reached a state the game marks as final, so each agent keeps bootstrapping from the value of the state a truncated step reaches, as Pardo et al.[^pardo2018] set out for a limit on time the agent does not observe.

A training episode from Blue's bedroom, which PQN and PPO play, also truncates once it takes `--environment.bedroom-multiplier` times the moving average of the lengths of the bedroom episodes that reached the goal plus `--environment.bedroom-buffer` steps, by default twice the average plus 2,000, after Mhammedi and Cohan's early termination.[^mhammedi2026] The average starts at the first such success and gives each later one the weight `--environment.bedroom-smoothing`, a checkpoint carries it across a resumed run, and the curriculum keeps its own, which averages the far shorter successes from its starts. Until the first success, `max-episode-steps` alone limits an episode, which also stays the cap afterward, so a goal farther than the buffer, such as the Pokédex, stays reachable. Each episode records the limit it started under, and an evaluation takes `max-episode-steps` alone, so its shares stay comparable with earlier runs.

Replayed over the episodes of five runs trained from Blue's bedroom, the limit with a buffer of 2,000 steps cuts 7.7% to 12.9% of each run's steps and cuts short 13 to 30 of its 5,584 to 6,616 successes, whereas a buffer of 500 steps cuts short 91 to 136.

## Settings

The table below is written from the help `squirtl train` prints for each `--environment.` setting, and `mise write` rewrites it.

<!-- settings:environment -->

| **Flag** | **Default** | **What It Sets** |
|---|---|---|
| `--environment.bedroom-buffer` | `2000` | *The steps a training episode from Blue's bedroom takes beyond `bedroom_multiplier` times the moving average of the lengths of the bedroom episodes that reached the goal before it truncates, which PQN and PPO apply once a bedroom episode has reached the goal and an evaluation never applies. Over five recorded runs, the default of 2,000 steps cuts short 13 to 30 successes of each, where 500 steps cut short 91 to 136.* |
| `--environment.bedroom-multiplier` | `2.0` | *The multiple of the moving average of the lengths of the bedroom episodes that reached the goal a training episode from Blue's bedroom takes before `bedroom_buffer` and then truncates, whose default is the early termination multiplier of Mhammedi and Cohan's Table 8.* |
| `--environment.bedroom-smoothing` | `0.9` | *The weight the moving average of the lengths of the bedroom episodes that reached the goal gives each new length, whose default is the smoothing factor of Mhammedi and Cohan's Table 8.* |
| `--environment.frame-shape` | `72, 80` | *The height and width in pixels each frame shrinks to, each dividing the screen's own, whose default is the half-resolution grayscale screen Pleines et al. observe.* |
| `--environment.frame-stack` | `4` | *The frames each observation stacks, the newest last, whose default follows Mnih et al.* |
| `--environment.frames-per-step` | `19` | *The frames a step advances from its press, by default the fewest under which a direction pressed on open ground moves Blue one square whichever way he faced and whichever frame the press lands on, covering the two-frame `OverworldLoop` turn pass before the 16-frame walk.* |
| `--environment.goal` | `event-got-starter` | *The flag whose first setting ends an episode, each flag `Event` declares before it paying the milestone, whose default is the starter and whose farthest is the Pokédex, since the old man lying across Viridian City's road north turns Blue back until `EVENT_GOT_POKEDEX` is set, as pret/pokered's `scripts/ViridianCity.asm` holds.* |
| `--environment.grid-size` | `48` | *The side in squares of the grid of reached positions centered on the player, by default one square per cell of the 48 by 48 crop Pleines et al. observe.* |
| `--environment.max-episode-steps` | `10240` | *The steps after which `TimeLimit` truncates an episode, by default the budget Pleines et al. start each episode with.* |

<!-- /settings:environment -->

The table below is written from the help `squirtl train` prints for each `--emulator.` setting, and `mise write` rewrites it.

<!-- settings:emulator -->

| **Flag** | **Default** | **What It Sets** |
|---|---|---|
| `--emulator.cartridge` | `data/rom.gb` | *The file holding the user's own ROM of the English Pokémon Blue, refused unless its SHA-1 is the one pret/pokered lists.* |
| `--emulator.hold` | `4` | *The frames a press holds its button down, since pret/pokered's `OverworldLoop` calls `DelayFrame` twice before each `JoypadOverworld`, reading the joypad every second frame, so four frames span two reads and a direction Blue is not facing turns him on the first and starts his walk on the second, while A or B still counts once at a prompt or menu because `JoypadLowSensitivity` in `home/joypad2.asm` repeats a held button only after 30 frames.* |
| `--emulator.open-window` | `false` | *Whether PyBoy draws the last frame of each step in an SDL2 window, pacing the steps at sixty a second, where otherwise a run draws nothing and advances as fast as the machine allows.* |

<!-- /settings:emulator -->

[^pleines2025]: Pleines et al. 2025. "Pokémon Red via Reinforcement Learning." *2025 IEEE Conference on Games (CoG)*: 1–8. <https://doi.org/10.1109/cog64752.2025.11114399>

[^kalyanakrishnan2021]: Kalyanakrishnan et al. 2021. "An Analysis of Frame-skipping in Reinforcement Learning." arXiv:2102.03718. <https://arxiv.org/abs/2102.03718>

[^pardo2018]: Pardo et al. 2018. "Time Limits in Reinforcement Learning." *Proceedings of the 35th International Conference on Machine Learning*, PMLR 80: 4045–4054. <https://proceedings.mlr.press/v80/pardo18a.html>

[^mhammedi2026]: Mhammedi and Cohan 2026. "Decoupling Exploration and Policy Optimization: Uncertainty Guided Tree Search for Hard Exploration." arXiv:2603.22273v4. <https://arxiv.org/abs/2603.22273v4>
