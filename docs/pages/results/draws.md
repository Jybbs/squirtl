# Draws by Rarity

When a lagging search group restarts, the search draws its copy across the squares holding the best winner's flags weighted by $`1 / \sqrt{C_\text{seen} + 1}`$, after Go-Explore's return probabilities[^ecoffet2021], rather than moving every lagging group onto the winner's one square as [Search](../methods/search.md#groups-and-winners) sets out. The deck below sets those draws beside resetting onto the winner across seeds 1 to 5, comparing the squares each setting reaches across the opening rooms and the presses spent to set each of the seven flags.

Select any room tab to inspect its paired Draws and Reset canvases side by side, pick a seed card to spotlight that seed across every room and flag, or scrub the press clock and click any flag row to snap to its arrival. The deck currently illustrates the comparison over example five-seed figures while the measured five-seed search runs await the upstream ranking and censored-time evaluation changes.

[^ecoffet2021]: Ecoffet et al. 2021. "First return, then explore." *Nature* 590(7847): 580–586. <https://doi.org/10.1038/s41586-020-03157-9>
