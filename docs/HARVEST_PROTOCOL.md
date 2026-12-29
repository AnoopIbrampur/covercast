# Harvest crew planning: test rules

Written on 2026-12-29, before any forecast was scored. At this point I had parsed one weekly report to check the parser and had not looked at any volumes over time. Changes after this commit are listed at the bottom with the reason.

## Question

Does covercast's method (forecast a range, then staff to the point where idle and short hours balance) save harvest labor cost on farms, compared with rules a grower could run on paper? And does weather help?

## Data

USDA "National Shipping Point Trends", weekly, December 2018 to September 2025. Each report gives three weeks of shipments per crop and growing district, and USDA's own call on whether the next two weeks go up, down or stay level.

- Volume shipped stands in for volume picked. That only makes sense for crops that are picked by hand and shipped within days, so stored, machine-picked and tree-held crops are out (apples, pears, grapes, potatoes, onions, carrots, citrus, avocados and similar). The list of included crops is fixed in `harvest/panel.py` before scoring.
- Only US districts. No imports or border crossings.
- A district-crop pair is included if it has at least 60 reported nonzero weeks before 2023. No pair is added or dropped because of how well it forecasts.
- At each report date, a method sees only numbers printed in that report or earlier ones, in their first-printed form if they had not been revised yet. The truth is the last printed figure for a week.

A district total is not a farm. It is smoother than any one farm's harvest. Results describe a farm whose harvest moves exactly like its district, scaled so the busiest week of the last year needs 100 workers.

## Split

- Development: reports before 2023-01-01. Features, settings and the best paper rule are chosen here only.
- Test: reports from 2023-01-01 on. Scored once, with walk-forward refits.
- Later check: anything after September 2025 is not in this archive. It needs USDA's data API and stays unseen until then.

## Test 1: weekly crew size, 2 to 4 weeks ahead

Costs per worker-week: idle time costs the wage, short time costs twice the wage (covercast's default), $24.42 an hour loaded, 40 hours. Repeated at 1.5x and 3x.

Paper rules: same as last week; last year's change over the same weeks applied to this week; last week adjusted by USDA's up/down/same call; and the average of the first two. Each gets a padding factor per lead time, tuned on past data only.

The model passes if its test cost is below the paper rule that was best in development, the 95% interval on the difference excludes zero (resampling whole calendar months, because districts move together), and the saving is at least 5%. Between 0 and 5% counts as real but too small to matter.

## Test 2: does weather help?

The same model with and without weather at the district's location: observed weather up to the report date, and separately the true weather over the coming weeks, which nobody could have. The second is a ceiling. If even the ceiling is under 2%, weather-based harvest forecasts are not worth building on this data.

## Test 3: how many visa workers to contract

Decided 10 weeks before the season starts, because H-2A job orders are filed 60 to 75 days ahead (20 CFR 655.121).

Costs: $3,000 per worker up front (an assumption; Farm Bureau puts federal fees alone above $2,000), wages on hours worked, a guarantee of at least 75% of contract hours, and 2x wage for each hour of picking the crew can't cover. Repeated at $2,000 and $5,000 up front and at 1.5x and 3x.

Paper rules: contract for last season's peak; for last season's average; and for the number that would have been cheapest last season. The method contracts for the number with the lowest average cost across past seasons, widened by how much seasons in other districts have shifted.

It passes if its total test-season cost is below the paper rule that was best in development and the 95% interval excludes zero (resampling districts).

## What I will report

All three tests, whichever way they go, including the cost settings where the answer flips.

## Changes

Made on 2026-12-29 while the data was still downloading, before any volume was compared with any forecast:

1. Data starts in February 2019, not December 2018. The first ten or so reports use an older hand-typed layout that would need a second parser.
2. A district is only scored while its busiest week of the past year is at least 20 units (2 million lb). Volumes are printed as whole units, so below that the rounding alone is more than 5% of the crew.
3. An outcome counts as known for training and padding only two weeks after it is first printed, when USDA's last revision is out.
4. "Federal fees alone above $2,000" should read "can exceed $2,000" per worker. The $3,000 total is still my assumption.
5. A report's week comes from two of three dates agreeing: the typed week line, the header date, the archive's release date. Two reports in March 2020 carry a stale week line; the figures they share with neighbouring reports confirm the outvoted line was wrong. The file archived for 15 January 2020 is a truck-rate report; the real one was posted again a day later.
6. Weeks after a district's "LAST REPORT" count as zero harvest and are scored. At first they had no outcome and were skipped, which hid the weeks when a season ends and a crew is most likely to be idle (about 17% of the weeks 2 to 4 ahead). A district that vanishes without that note may have been renamed or regrouped, so its later weeks stay unknown and unscored.
7. The paper rule "average of the first two" averages the two crew sizes. My first version averaged their logs, which goes to almost nothing when last year's season had ended, an unfair handicap for the rule.
8. Paper rules at season start. After change 6, a district that had not started by this week last year has a base of zero, and "last year's change" from zero reads as several-hundred-fold growth. Where last year's base week had no harvest the rule now says "no change", and it never plans past the busiest week of the past year. Without this the paper rules would have been easy to beat for a silly reason.
9. A week whose report says "LAST REPORT" is not forecast. The answer is already printed.
10. Test 3 now treats a district that vanishes without a note the way test 1 does: unknown. A season that contains unknown weeks is not used, either as history or as a result.
11. A development week or season counts only if its last outcome was settled before 2023-01-01, so nothing from the test period helps pick a paper rule. A test season counts only if it finished inside the data.
12. With every report in, 246 of the 330 times a district dropped out before 2023 carry a "LAST REPORT" note. Of the 84 without one, 51 were back within six weeks, which leaves 33 unexplained. About 1.3% of development weeks and 1.5% of test weeks have an unknown outcome and are not scored.
13. Three regions were reworded after 2022 and are joined under one name: "Western and Central New York" became "New York", "Western Arizona" was "Central and Western Arizona" for a season, and the winter desert region (Imperial, Coachella, western Arizona) changed three times. In each case no crop is ever printed under two of the names in the same week. New combined areas such as "South and Central California" cover different ground and are not joined to anything.
14. USDA changed the layout of the desert entries in December 2024, and the parser now reads both.

## Frozen before the test run

Development results, 2021 and 2022 (72 crop-district pairs). No setting was changed after seeing them.

- Test 1: the best paper rule is the average of "same as last week" and "last year's change". The model cost 19% less, and was cheaper in 24 of 24 months. Replacing everything printed after a report with random numbers changes none of the forecasts.
- About a third of that saving comes from weeks when the season had ended. A grower can see that coming in their own field, so the test will also report the saving without those weeks (14% in development).
- Test 2: weather changed the cost by less than 1%, even with perfect knowledge of the coming weeks.
- Test 3: the best paper rule is the number that would have been cheapest last season. The method did not beat it (0.2% dearer, interval includes zero).

The test period is scored once from the commit that adds this section.

## Corrections after the test run

The test was scored once from `a0ef5c1`. A review of that run then found two mistakes of mine. Both were fixed from names, dates and coverage before looking at any new score. No feature, setting or paper rule changed. The first run's numbers are kept next to the corrected ones.

1. Weeks after a "LAST REPORT" counted as zero harvest with no end date. A district that finished a season normally and was then regrouped under another name became whole seasons of zero: 9 of the 135 test seasons in test 3 (South Georgia peppers is one). Now the zeros hold until the next season is due, a year after the last one began, with eight weeks' grace for a late start. After that the district is unknown. A weekly forecast is scored only if at least 39 of its past 52 weeks are known, because the crew is scaled to the busiest of them.
2. The interval for test 3 resampled crop-district pairs, not districts as written above. Crops in one valley move together, so it came out too narrow. It now resamples districts.

A first version of fix 1 had no grace period. It would have dropped 26 real seasons, mostly late ones, so it was replaced before any scoring.

## Fresh test: reports after September 2025

Written on 2026-12-29, after the results above and before looking at any volume from the new period.

**What I have already seen.** USDA's data feed (My Market News report 1662) covers February 2021 to now. I downloaded all of it to check the layout. For reports after 2025-09-22 I have looked at crop names, district names, dates and row counts, and at no volumes. The older part was compared with the PDF reports and used to work out how the feed shows that a season is over.

**The question.** Does the same model, with nothing changed, still beat the paper rule on months it has never seen? Same 72 crop-district pairs, features, settings, padding and refits every eight weeks. The paper rule is `blend`, fixed, not picked again.

**Forecasts scored.** Those made from the report for the week ending 2025-09-27 up to the last one whose outcome is printed, 2 to 4 weeks ahead.

**Main result.** Model against `blend`, short hours at twice the wage, counting only weeks when the district was still harvesting. The number to compare it with is the 21% above, not the 24%. I use harvest weeks because the feed leaves out the "LAST REPORT" note, so a season's end has to be inferred, and this way the inference can't create or remove a scored week. It passes on the same terms as test 1: the 95% interval excludes zero (whole calendar months) and the saving is at least 5%. I will also say whether 21% falls inside the new interval. There are only about 15 months, so the interval will be wide.

**Also reported, whichever way they go.** All weeks including inferred season ends; short hours at 1.5 and 3 times the wage; the other paper rules; and visa workers, as a description only, because one year holds few seasons. Weather is not tested again.

**Season ends in the feed.** A district counts as finished when it is missing from three reports in a row and its last entry said shippers were finishing, said movement would decrease, or had no movement text. The zeros start the week after the last entry, and a method only learns of them once the third report is out. Fewer than three missing reports at the end of the data stay unknown. No forecast is dropped because a season turns out to have ended: that would use the future.

**Data.** PDF reports up to the week ending 2025-09-20, the feed after that, in a separate file.

**Checks that must pass before scoring.**
1. Built from both sources, the 72 pairs carry the same figures over the weeks they share.
2. A rehearsal: pretend the PDFs stopped in June 2024, run the next 66 weeks from the feed, and compare with the PDF result for the same weeks. The saving in harvest weeks has to agree within about 2 points.
3. In that rehearsal, replacing later reports with noise changes neither the forecasts nor which forecasts exist.
4. The published test still gives the published numbers.
5. Coverage of the new period, looking only at whether a figure is printed: pairs with no entries, and whole seasons of zeros.

**After scoring.** The first scored number is the headline. If I find a mistake later, the correction goes next to it and does not replace it.

### Checks, all done before scoring

1. Over the 72 pairs and the weeks both sources share, 26,688 figures: none are missing from the feed and 21 differ. The feed also has three reports the PDF archive lacks. USDA's up, down or same call agrees 99.6% of the time.
2. Rehearsal, June 2024 to September 2025: the model saves 24.6% in harvest weeks with the PDFs and 24.8% with the feed. No week that was still being harvested became a zero. The feed gives more zero weeks after a season, which touches only the all-weeks number.
3. Replacing later reports with noise changed no forecast, and not which forecasts exist (1,456 rows).
4. The published test reproduces exactly.
5. Coverage: 66 reports, none missing. 3,826 forecasts in harvest weeks, from 47 pairs in 16 calendar months (September 2025 has one report). Nine of the 72 pairs have no figures at all in the period, most of them already gone before it. No season is all zeros. 55 visa-worker seasons.

Settled while building the loader, with volumes hidden: figures the feed leaves in an entry's text (the winter desert region) are read from there; a trace or unavailable mark is treated as in the PDFs; and a district listed without figures is not "missing" from that report.

The period is scored once from the commit that adds this section.

### Result

Scored once, from `f5b4759`. In harvest weeks the model cost 20.9% less than `blend` (95% interval 14.3% to 27.3%, 15 of 16 months), which passes. The earlier 21.1% is inside that interval. The rest is in [HARVEST.md](HARVEST.md).

### Corrections after scoring, 2026-12-29

The score did not change. Three things written above were wrong or incomplete.

1. "This way the inference can't create or remove a scored week" is false. No scored outcome is inferred, but a forecast needs 39 known weeks out of 52, and inferred zeros count as known. They are also in the training data. 1,090 of the 3,826 harvest-week forecasts exist only because of an inferred season end. On the other 2,736 the saving is 20.4% (15 of 16 months, interval excludes zero). This check was made after seeing the result.
2. The feed has four reports the PDF archive lacks, not three, and 528 of the 26,688 figures compared exist only in the feed.
3. The fresh split now stops at the week ending 2026-12-26, so refreshing the data can't change what was scored. It still reproduces the committed result exactly.
