<!-- help -->

# `squirtl shorten`

Cuts from a search's demonstration each stretch between two of its steps that stand on the same square of the same map with the same flags set and no battle under way, keeping a cut only where the shortened presses, played from Blue's bedroom at the demonstration's `timer_div`, set every flag in the same order and reach the goal. Where a cut changes the game's random numbers so that a later press plays otherwise, it searches over presses for a later step on the same square with the same flags, and drops the cut where `--bound` states are expanded first.

The shortened demonstration is written into a run of its own under `data/runs/`, whose settings are the search's and whose record names the search it shortens, which `--curriculum.demonstration` reads and `squirtl watch` plays. The command prints the run's directory and logs each segment's end before and after shortening, beside the steps the curriculum would train it at the demonstration's pace.

Each of these exits 1 before any directory is made:

- A directory holding no run, or no episode reaching the goal from Blue's bedroom
- A cartridge the emulator refuses, or one leaving a state of another digest than the run recorded
- A demonstration whose own presses play other squares than it did
- Shortened presses that set the flags in another order than the demonstration does or end short of the goal
- A working directory no git clone holds

```console
squirtl shorten [OPTIONS] DIRECTORY
```

<!-- /help -->

<!-- settings -->

## Settings

| **Flag** | **Default** | **What It Sets** |
|---|---|---|
| `DIRECTORY`, `--directory` | *required* | *The run's directory under `data/runs/`.* |
| `--bound` | `1024` | *The states the search for a rejoin expands before the cut that needed it is dropped.* |

<!-- /settings -->
