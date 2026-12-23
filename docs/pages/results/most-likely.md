# The Most Likely Press

Each PPO evaluation plays its episodes a second time under the same seeds taking its most likely press at every step, as [The Episodes](../methods/evaluation.md#the-episodes) sets out, while the [learning curves](./curves.md) and the [comparison against random presses](./comparison.md) read the sampled episodes alone. Each PPO seed's count of the sampled episodes reaching the goal stands here one evaluation at a time, beside its count at the most likely press wherever the two counts differ.

## Under Sticky Actions

Because a policy taking its most likely press meets only the reset's DIV draw, each evaluation plays its 30 episodes once more for every agent at its most likely press under sticky actions, repeating the previous step's press with probability 0.25 at each step past the first, as Machado et al.[^machado2018] test a policy's robustness in Section 5.2. Each agent's share of episodes reaching the goal and mean steps to it at the last evaluation stand below, while every comparison on the other Results pages still reads the sampled or epsilon-greedy episodes. Runs recorded before this play was added lack it and read as `Not recorded`.

[^machado2018]: Machado et al. 2018. "Revisiting the Arcade Learning Environment: Evaluation Protocols and Open Problems for General Agents." *Journal of Artificial Intelligence Research* 61: 523–562. <https://doi.org/10.1613/jair.5699>
