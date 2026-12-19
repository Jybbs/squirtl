# Where Truncated Episodes End

An episode `TimeLimit` truncates before it reaches the goal leaves its last flag, the map and square it stands on, and what the game's memory holds about the scene, so a failure groups by the state it ended in. Each outcome records, at its episode's last step, the map in `wCurMap`, the scene of Pallet Town in `wPalletTownCurScript` and of Oak's lab in `wOaksLabCurScript`, the party's size in `wPartyCount`, the battle in `wIsInBattle`, and `wJoyIgnore`, which a scene sets nonzero while it holds the player's buttons, as Oak's walk to the player in Pallet Town does. A map other than those two has no scene read. Recording them changes nothing in the reward.

The table below counts each run's truncated episodes at its last evaluation by the flag they set last and the map and scene they ended in, beside the episodes among them that ended while the game ignored the joypad. A PPO run's rows count its sampled episodes alone, leaving out its episodes at the most likely press. Outcomes written before these values were recorded hold none, so their rows read `not recorded`. `mise write` rewrites the table from the runs under `docs/runs/`.

<!-- endings -->

| **Run** | **Agent** | **Last flag** | **Map** | **Scene** | **Episodes** | **Ignoring the joypad** |
|---|---|---|---|---|---|---|
| `20261111T020549.763312Z` | PQN, curriculum, seed 4 | none | not recorded | not recorded | 30 | not recorded |
| `20261111T020551.710189Z` | PQN, bedroom, seed 4 | none | not recorded | not recorded | 30 | not recorded |
| `20261111T020603.026756Z` | PQN, curriculum, seed 5 | none | not recorded | not recorded | 30 | not recorded |
| `20261111T020603.100736Z` | DQN, bedroom, seed 1 | none | not recorded | not recorded | 30 | not recorded |
| `20261111T020604.873861Z` | PQN, bedroom, seed 5 | none | not recorded | not recorded | 30 | not recorded |
| `20261111T020604.912486Z` | DQN, bedroom, seed 2 | none | not recorded | not recorded | 30 | not recorded |
| `20261111T020609.898794Z` | DQN, bedroom, seed 3 | none | not recorded | not recorded | 30 | not recorded |
| `20261111T020614.873002Z` | DQN, bedroom, seed 4 | none | not recorded | not recorded | 30 | not recorded |
| `20261111T020619.922380Z` | DQN, bedroom, seed 5 | none | not recorded | not recorded | 30 | not recorded |
| `20261111T020644.679152Z` | PQN, curriculum, seed 1 | none | not recorded | not recorded | 30 | not recorded |
| `20261111T020647.886274Z` | PQN, bedroom, seed 1 | none | not recorded | not recorded | 30 | not recorded |
| `20261111T021753.346516Z` | PQN, curriculum, seed 2 | none | not recorded | not recorded | 30 | not recorded |
| `20261111T021755.026391Z` | PQN, curriculum, seed 3 | none | not recorded | not recorded | 30 | not recorded |
| `20261111T021755.393320Z` | PQN, bedroom, seed 2 | none | not recorded | not recorded | 30 | not recorded |
| `20261111T021756.525800Z` | PQN, bedroom, seed 3 | none | not recorded | not recorded | 30 | not recorded |
| `20261114T203725.134465Z` | PPO, curriculum, seed 4 | none | not recorded | not recorded | 1 | not recorded |

<!-- /endings -->
