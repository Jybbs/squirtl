# Widening the Rollback

When every particle of a search group dies, rolling back by one to three generations can leave the group inside the same dead end, so doubling the upper end of `--search.rollback` on each consecutive rollback before the group's winner earns more reward follows Luby, Sinclair, and Zuckerman's doubling schedule[^luby1993] to climb out of deeper traps. The comparison below sets the doubling range against keeping `--search.rollback` fixed at 1 to 3 over seeds 1 to 5 at the default search settings, tracing each seed's rollbacks, deepest depth, and presses to each flag from the first press to the run's end, and keeping the doubling range only where some group dies and the goal flag sets sooner at $p \le 0.05$.

[^luby1993]: Luby et al. 1993. "Optimal speedup of Las Vegas algorithms." *Information Processing Letters* 47(4): 173–180. <https://doi.org/10.1016/0020-0190(93)90029-9>
