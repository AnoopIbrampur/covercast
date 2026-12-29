# Harvest crews: what the tests found

Can covercast's method, forecast a range and then staff to the point where idle and short hours balance, plan picking crews on farms? The rules were written down first, in [HARVEST_PROTOCOL.md](HARVEST_PROTOCOL.md).

| question | answer on January 2023 to September 2025 |
|---|---|
| Does it beat a rule you could run on paper, 2 to 4 weeks ahead? | Yes. 24% less wasted labor cost than the best of the four rules I tested |
| Does weather help? | No. Not even perfect knowledge of the coming weeks |
| Does it pick a better number of visa workers, 10 weeks ahead? | Barely. 1% cheaper, and another simple rule did slightly better |

**It held up on new data.** I then tested the same method and settings on 15 months of reports it had never seen. It saved 21% in harvest weeks, the same as before. See "Fresh test" below.

**The first test period was scored twice.** A review of the first run found two mistakes of mine, so I fixed them and scored again. The numbers for that period are the corrected ones. Both sets are under "The correction" below.

## The data

USDA's weekly [shipping point reports](https://esmis.nal.usda.gov), 338 weeks from February 2019 to September 2025. The forecasts cover 72 crop and district pairs: strawberries, lettuce, celery, peppers, tomatoes and other crops picked by hand. Volume shipped stands in for volume picked.

**These are districts, not farms.** A district total is smoother than any one farm. The numbers below describe an imaginary farm whose harvest moves exactly like its district and which needed 100 workers in its busiest week of the past year. No grower has looked at this.

## Weekly crews

Wasted cost is idle hours at $24.42 plus short hours at twice that, per farm-week.

| method | 2 weeks | 3 weeks | 4 weeks | all |
|---|---:|---:|---:|---:|
| model | $19,454 | $21,122 | $22,409 | $20,986 |
| average of the next two rules | $24,922 | $27,906 | $29,985 | $27,588 |
| last year's change | $28,836 | $30,678 | $31,441 | $30,310 |
| same as last week | $26,456 | $31,333 | $35,167 | $30,958 |
| USDA's outlook, turned into a number by me | $26,455 | $31,877 | $36,294 | $31,510 |

USDA only says whether volume will rise, fall or hold, and only for the next two weeks. The size of the change, and its use at 3 and 4 weeks, are my additions, so that row isn't a verdict on USDA.

- Against the best paper rule the saving is $6,602 a week (95% interval $5,321 to $7,950). The model was cheaper in 30 of 33 months and for 57 of the 59 pairs with enough data to score.
- The 24% is a share of wasted cost, not of payroll. That imaginary farm needs 52 workers in an average week, a payroll of about $51,000, so the saving is about 13% of payroll.
- Part of the gain is spotting that a season has ended, which a grower can see for themselves. Leaving those weeks out, the saving is 21%.
- It holds at other prices for being short: 22% at 1.5 times the wage, 27% at 3 times.
- It is still wrong a lot. $20,986 a week is a large miss on a $51,000 payroll.
- It assumes the crew can be resized every week. A visa crew with guaranteed hours can't be, so this applies to flexible labor.

## Weather

Adding recent rain, temperature, heat and frost made the cost 0.2% worse. Adding the true weather of the weeks ahead, which nobody could have, made it 0.6% worse. Both are within noise, so the finding is no measurable help in either direction.

This only covers district totals with one weather point per district, and some districts are hundreds of miles wide. Weather that ruins a single field can vanish in a district total.

## Visa workers

H-2A workers have to be requested 60 to 75 days ahead, with at least three-fourths of the contract hours guaranteed.

| method | workers | season cost |
|---|---:|---:|
| best possible in hindsight | 70 | $1,579,511 |
| last season's average | 63 | $1,713,729 |
| the method | 72 | $1,719,184 |
| what would have been cheapest last season | 76 | $1,736,219 |
| last season's peak | 100 | $2,062,844 |

By the rules I set, this passes: 1.0% cheaper than the paper rule that was best in development, with an interval that excludes zero ($9,770 to $25,488), over 128 seasons in 23 districts. I don't count it as a win. In development it was no better, last season's average came out slightly cheaper on the test, and at 3 times the wage for being short it was 1.0% dearer.

The useful finding is simpler. Contracting for last season's peak was the most expensive choice at every cost setting I tried, by 11 to 27%.

The $3,000 up-front cost per worker is my assumption.

## The correction

The first run, from commit `a0ef5c1`, had two mistakes. A district that finished a season and was then regrouped under another name counted as a whole season of zero harvest. And the interval for visa workers treated crops in the same valley as independent. The fixes were chosen from names, dates and coverage before looking at any new score, and no feature, setting or paper rule changed. But I had already seen the first result, so this is not as clean as a single scoring.

| test result against the best paper rule | first run | corrected |
|---|---:|---:|
| weekly crews | -23.1% | -23.9% |
| weekly crews, season weeks only | -19.8% | -21.1% |
| recent weather added | +0.1% | +0.2% |
| perfect weather added | +0.2% | +0.6% |
| visa workers | -1.0% | -1.0% |
| visa workers, short hours at 3x | -1.9% | +1.0% |
| forecasts scored | 10,587 | 9,580 |
| seasons scored | 135 | 128 |

The two weather rows compare with the model without weather. Full output for both runs is in [artifacts/results/harvest](../artifacts/results/harvest).

## Fresh test: September 2025 to December 2026

Because the first period had been scored twice, I ran one more test on reports that came out after it. The rules were pushed first (`a90b4fb`), then the code and data were frozen (`f5b4759`), and it was scored once. The method and settings did not change. As before, the model is refit every eight weeks on reports that were already out.

The main number counts only weeks when a district was still harvesting. USDA's data feed leaves out the note that a season is over, so I have to infer it, and counting only harvest weeks means no scored outcome is a guess. The guess still has some say: it helps decide whether a district has enough known history to be forecast, and it feeds the training data. Checked afterwards, 1,090 of the 3,826 forecasts exist only because of it. Without them the saving is 20.4% (95% interval $3,310 to $7,116 a week), so the result does not rest on it.

| wasted cost per farm-week, harvest weeks | 2 weeks | 3 weeks | 4 weeks | all |
|---|---:|---:|---:|---:|
| model | $18,705 | $21,097 | $23,017 | $20,851 |
| average of the next two rules | $23,596 | $26,381 | $29,475 | $26,363 |
| last year's change | $27,531 | $29,990 | $32,042 | $29,762 |
| same as last week | $26,248 | $30,608 | $34,439 | $30,264 |
| USDA's outlook, turned into a number by me | $25,470 | $30,114 | $34,540 | $29,855 |

- **It passes.** The saving is $5,512 a week, or 20.9% (95% interval 14% to 27%). The earlier test gave 21.1%. The model was cheaper in 15 of 16 months and for 44 of 47 crop-district pairs, over 3,826 forecasts.
- The saving is uneven. In 4 of the 16 months it was under 6%, including one small loss.
- That is about 11% of the imaginary farm's payroll in those weeks.
- Counting all weeks, with inferred season ends, the saving is 25%. At 1.5 times the wage for short hours it is 18% in harvest weeks, and at 3 times 25%.
- Visa workers, as a description only: 1.9% cheaper than the paper rule over 55 seasons, with an interval that includes zero, and level with last season's average. The answer moves with the assumed cost of being short: at 1.5 times the wage the interval excludes zero (2.2% cheaper), and at 3 times the method is about 7% cheaper than last season's average. That broadly fits the earlier reading that this part doesn't earn its keep.

Only 47 of the 72 pairs could be scored. Nine have no figures in the period, most of them already gone before it, 13 are too small and 3 have too little recent history. (The first test scored 59.) The test covers one full year, so it says little about unusual years. It is still districts, not farms.

## The planner

`covercast harvest plan STRAWBERRIES "OXNARD"` gives a crew for each of the next four weeks and a number of visa workers for the next season there is still time to file for. It uses the newest reports in `data/`. USDA publishes one a week, and `covercast harvest feed` fetches it. If the data is more than two weeks old, the planner says so.

Of the 72 crop-district pairs, 24 can be planned from the report for the week ending 26 December 2026. Of the rest, 37 are out of season or no longer reported, 8 are too small and 3 have too little recent history, and the planner says which. It gives no visa-worker number for a district USDA has not reported for a year.

The low-to-high range is meant to hold the outcome 80% of the time. On 11 dates from October 2025 to November 2026 it held 80% of 1,013 outcomes. On ten earlier dates, 2023 to 2025, it also held 80%. It is less reliable in autumn, when picking moves from the coast to the desert. On the November dates it held 60% in 2023, 59% in 2024, 66% in 2025 and 76% in 2026. The ranges are wide, typically 50 to 80 workers for a farm that peaks at 100, because one width is used for steady and volatile districts alike.

The plan is for a farm that moves exactly like its district. A grower's own fields should overrule it.

The same plans are on the [farm page](https://anoopibrampur.github.io/covercast/harvest/) of the demo, for any farm size. A [scheduled job](../.github/workflows/weekly.yml) looks for a new report every weekday evening, rebuilds the page, runs the tests, commits to main and publishes. It refuses a report that looks broken: far fewer or more entries than the week before, or figures that don't match the ones the previous report gave for the same weeks. The page then keeps the old plan. It checks its own age in any case: it warns after about two weeks and stops showing crew numbers once all four planned weeks have passed.

To publish a report that was refused but is right, start the job by hand with "Publish a report even if it looks wrong". To update by hand instead, run `covercast harvest feed` and `covercast harvest site`, then commit `data/` and `site/`.

## What isn't covered

- Reports after September 2025 come from USDA's data feed. The parsed copy is in `data/`, and refreshing it needs a free USDA key.
- About 1.5% of test weeks have no known outcome, because a district vanished from the report without a note.
- For eight berry, lettuce, broccoli and cauliflower crops, USDA printed a combined "South and Central California" area during 2024 and 2025. Most of the old districts kept being printed beside it, but Oxnard romaine, Santa Maria red leaf and the Salinas berries were mostly missing while it ran, so some of their volume may have moved there.
- Productivity is assumed constant. In practice pickers are slower at the start and end of a season.
- The model says nothing about finding the workers.
