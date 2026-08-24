---
name: concentration-analysis
description: How to read a portfolio's concentration and whether its diversification is actually working - the difference between a herfindahl index and the largest single position, what a rising average correlation does to both, and which dimensions this data can and cannot separate. Use when the user asks how concentrated they are, whether they are diversified, whether one holding is too large, or whether their positions move together.
metadata:
  loading: on_demand
---

# Reading concentration

Call `get_risk_metrics`. It returns `metrics`, a list of rows, each with a
`metric` name and either a `value` or an `unavailable_kind`. The four rows this
analysis is about are `hhi`, `top1_weight`, `avg_pairwise_corr` and
`portfolio_sigma_ann`. `get_positions` carries the per-holding `weight`,
`currency` and `exchange` you need to say *where* the concentration sits.

## The two concentration figures answer different questions

`top1_weight` is the share of the largest single position. It answers "how much
rides on one name".

`hhi` is the sum of squared weights over every position. It answers "how many
positions is this portfolio effectively made of" - the reciprocal of the index
is that effective count, and it is a derived figure, so it carries its own
derivation marker like any other.

The two disagree in a way worth stating. A portfolio can have a modest largest
position and still be concentrated, because concentration is a property of the
whole distribution and not of its maximum. Quoting only the larger of the two
numbers is the mistake to avoid; quote both, and say which question each answers.

## Correlation decides whether the count means anything

`avg_pairwise_corr` is the average correlation between the holdings over the
shared window. An effective position count assumes the positions are distinct
bets, and a rising average correlation is precisely the failure of that
assumption: twenty holdings that move together are closer to one position than
to twenty, and no concentration figure computed from weights alone can see it.

So read the two together. A low `hhi` with a high `avg_pairwise_corr` is the
case where the weights say diversified and the behaviour says otherwise, and it
is the finding worth putting first when it is true.

`common_days` is how many dates the correlation window actually shared, and
`n_obs` is how many observations went into a given row. A correlation over few
shared days is weak evidence and the number of days belongs in the sentence.

## Refusals are findings, not gaps to fill

A metric row with an `unavailable_kind` has no value and must not be given one:

- `not_enough_holdings` - the figure needs more positions than the portfolio has
- `insufficient_history` - the shared window is too short for the estimate
- `weights_withheld` - a position could not be valued, so the total is withheld
  rather than made partial, and every share of that total goes with it

The third is the one to explain rather than restate. Concentration is a share of
a total; when the total is incomplete, a share of it would be a smaller number
than the truth and would read as *less* concentrated, so it is withheld.
`data_quality` says which prices were `stale` and what the `coverage` was.

## Which dimensions this data can separate

From `get_positions` you can group weight by `currency` and by `exchange`, and
those are real answers to "am I concentrated in one market".

There is no sector, industry or country field in this data. If the user asks
about sector concentration, say that the data does not carry sectors rather than
inferring one from a ticker - a guessed sector is a fabricated grouping, and
every figure computed over it inherits that.

Risk budgeting - each holding's contribution to portfolio volatility - is not
computed either. `portfolio_sigma_ann` is the portfolio's own figure, and
`unadjusted` lists the symbols whose series was not adjustment-corrected, which
is a caveat on it rather than a decomposition of it.
