# Results

## Sabotage

`uv run python bench/sabotage.py`, seed 0, Python 3.12.16, 120 sabotages in about 95 seconds.

| Almost at | Changed behaviour | Reported | Only a law told you | Missed |
|---|---|---|---|---|
| `93cedb3`, laws only (draft of this script) | 98 | 37 | - | 61 |
| `c0edf30`, answers and laws compared | 99 | 84 | 19 | 15 |

The two rows use the same 120 sabotages. One probe was improved in between, because Almost had found a real
change that the probe missed. That is why the total went from 98 to 99.

Before this script existed, a rough version of it, with other sabotages, scored 44 of 119.

The 15 misses have three causes:

- 6 go wrong only on inputs longer than 12 items. Almost generates lists of up to 6 items and random text of up to 8 characters.
- 6 sit behind an optional argument, such as `quantiles(..., method="inclusive")`. Almost passes only required arguments.
- 3 need special text, `~` or `..`, that random characters rarely spell. Both strings appear in the code being tested.

What the numbers do not say:

- The code is three standard library modules, full of small functions on text, bytes and lists. Almost was
  developed while looking at the same modules. Expect less elsewhere.
- Sabotages are single small edits. Real mistakes are often larger, and often in code Almost cannot call.

## Real commits

Not run yet. `RULE.md` and `commits.json` hold the rule and the 73 commits it chose: 33 that should be quiet and
40 that should be loud.
