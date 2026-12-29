# Harvest crews: what the tests found

Can covercast's method, forecast a range and then staff to the point where idle and short hours balance, plan picking crews on farms? The rules were written down first, in [HARVEST_PROTOCOL.md](HARVEST_PROTOCOL.md), along with every change made before scoring. January 2023 to September 2025 was scored once, from commit `a0ef5c1`.

| question | answer on 2023-2025 |
|---|---|
| Does it beat a rule you could run on paper, 2 to 4 weeks ahead? | Yes. 23% less wasted labor cost |
| Does weather help? | No. Not even perfect knowledge of the coming weeks |
| Does it pick a better number of visa workers, 10 weeks ahead? | Barely. 1% cheaper, and another simple rule did slightly better |

## The data

USDA's weekly [shipping point reports](https://esmis.nal.usda.gov), 338 weeks from February 2019 to September 2025. The forecasts cover 72 crop and district pairs: strawberries, lettuce, celery, peppers, tomatoes and other crops picked by hand. Volume shipped stands in for volume picked.

**These are districts, not farms.** A district total is smoother than any one farm. The numbers below describe an imaginary farm whose harvest moves exactly like its district and which needed 100 workers in its busiest week of the past year. No grower has looked at this.

## Weekly crews

Wasted cost is idle hours at $24.42 plus short hours at twice that, per farm-week.

| method | 2 weeks | 3 weeks | 4 weeks | all |
|---|---:|---:|---:|---:|
| model | $20,054 | $21,791 | $22,848 | $21,555 |
| average of the next two rules | $25,284 | $28,388 | $30,442 | $28,022 |
| last year's change | $29,164 | $31,275 | $32,101 | $30,838 |
| same as last week | $26,716 | $31,608 | $35,242 | $31,162 |
| USDA's own two-week outlook | $26,790 | $32,216 | $36,348 | $31,755 |

- Against the best paper rule the saving is $6,466 a week (95% interval $5,199 to $7,757). The model was cheaper in 30 of 33 months and for 55 of the 59 pairs with enough data to score.
- For scale, that imaginary farm needs 52 workers in an average week, a payroll of about $51,000.
- Part of the gain is spotting that a season is about to end, which a grower can see for themselves. Leaving those weeks out, the saving is 20%.
- It holds at other prices for being short: 22% at 1.5 times the wage, 26% at 3 times.
- It is still wrong a lot. $21,555 a week is a large miss on a $51,000 payroll.

## Weather

Adding recent rain, temperature, heat and frost changed the cost by less than 0.1%. Adding the true weather of the weeks ahead, which nobody could have, made it 0.2% worse. A better weather forecast can't fix that.

Two reasons to be careful with this. Each district gets one weather point, and some districts are hundreds of miles wide. And weather that ruins a single field can vanish in a district total.

## Visa workers

H-2A workers have to be requested 60 to 75 days ahead, with at least three-fourths of the contract hours guaranteed.

| method | workers | season cost |
|---|---:|---:|
| best possible in hindsight | 66 | $1,519,521 |
| last season's average | 61 | $1,710,021 |
| the method | 70 | $1,720,726 |
| what would have been cheapest last season | 73 | $1,738,456 |
| last season's peak | 100 | $2,051,832 |

By the rules I set, this passes: 1.0% cheaper than the paper rule that was best in development, interval excluding zero, over 135 seasons. I don't count it as a win. In development it was no better, last season's average came out slightly cheaper on the test, and at 3 times the wage for being short the interval includes zero. The useful finding is simpler. Contracting for last season's peak costs 18 to 20% more than any of the other choices.

The $3,000 up-front cost per worker is my assumption.

## The planner

`covercast harvest plan STRAWBERRIES "SANTA MARIA"` gives a crew for each of the next four weeks and a number of visa workers. Its low-to-high range is meant to hold the outcome 80% of the time. On ten dates across the test period it held 81% of 1,025 outcomes, but only 59% and 63% on the two November dates, when picking moves from the coast to the desert. The ranges are also wide, typically 50 to 90 workers for a farm that peaks at 100, because one width is used for steady and volatile districts alike.

## What isn't covered

- Data stops in September 2025. Newer reports need a free USDA API key.
- About 1.5% of test weeks have no known outcome, because a district vanished from the report without a note.
- Productivity is assumed constant. In practice pickers are slower at the start and end of a season.
- The model says nothing about finding the workers.
