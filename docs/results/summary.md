# Results of the last full run

Written by `garissa-flood report`. Do not edit by hand.

## Land under water at some point between 2024-04-26 and 2024-05-20, all dates added together

| map | flood_km2 | cropland_ha | people |
|---|---|---|---|
| radar | 58.9 | 2,259 | 2,817 |
| optical | 106.6 | 3,238 | 11,245 |
| either | 116.8 | 3,633 | 11,497 |

The floodplain searched is 812 km2, with 8,821 ha of mapped cropland and
101,809 people. Permanent water is not counted.

## Flood by date

| map | date | flood_km2 | cropland_ha | people | clear_share |
|---|---|---|---|---|---|
| radar | 2024-04-02 | 2.0 | 3 | 79 | n/a |
| radar | 2024-04-14 | 1.9 | 15 | 0 | n/a |
| radar | 2024-04-26 | 8.9 | 292 | 41 | n/a |
| radar | 2024-05-08 | 56.7 | 2,215 | 2,817 | n/a |
| radar | 2024-05-20 | 4.8 | 118 | 0 | n/a |
| radar | 2024-06-01 | 6.0 | 173 | 74 | n/a |
| radar | 2024-06-13 | 5.5 | 137 | 61 | n/a |
| radar | 2024-06-25 | 4.7 | 118 | 149 | n/a |
| optical | 2024-02-14 | 1.6 | 23 | 6 | 0.39 |
| optical | 2024-04-14 | 4.7 | 109 | 96 | 0.59 |
| optical | 2024-04-29 | 43.3 | 1,580 | 10,879 | 0.26 |
| optical | 2024-05-09 | 0.7 | 13 | 0 | 0.13 |
| optical | 2024-05-14 | 92.8 | 2,761 | 7,038 | 0.89 |
| optical | 2024-05-19 | 18.0 | 455 | 1,196 | 0.80 |
| optical | 2024-06-03 | 17.3 | 478 | 770 | 0.94 |
| optical | 2024-06-13 | 1.6 | 59 | 73 | 0.31 |

`clear_share` is the part of the floodplain the optical image could see.

## Health facilities on open maps

| status | facilities | hospitals |
|---|---|---|
| clear | 11 | 10 |
| near water | 1 | 1 |

Closest to the water:

| name | level | metres_to_flood |
|---|---|---|
| Garissa Nursing Home Ltd | hospital | 356 |
| Al Jezeera Hospital | hospital | 551 |
| Garissa Provincial Hospital | hospital | 904 |

"Near water" means within 500 m. Open maps hold 12 facilities here.

## Five H3 cells with the most people in the water (either map)

| h3 | flooded_pct | people_in_water | cropland_ha |
|---|---|---|---|
| 887a7142dbfffff | 72 | 1,953 | 28 |
| 887a7142d9fffff | 41 | 1,813 | 12 |
| 887a7142d1fffff | 39 | 1,396 | 9 |
| 887a71428bfffff | 13 | 977 | 2 |
| 887a7142d7fffff | 60 | 778 | 25 |

## Radar against optical

| radar | optical | days_apart | zone | clear_share | radar_km2 | reference_km2 | precision | recall | f1 | iou |
|---|---|---|---|---|---|---|---|---|---|---|
| 2024-04-26 | 2024-04-29 | 3 | north (rule chosen here) | 0.01 | 0.0 | 0.0 | n/a | n/a | n/a | n/a |
| 2024-04-26 | 2024-04-29 | 3 | south (held out) | 0.52 | 1.8 | 43.3 | 0.99 | 0.04 | 0.08 | 0.04 |
| 2024-05-08 | 2024-05-09 | 1 | north (rule chosen here) | 0.22 | 0.0 | 0.6 | 1.00 | 0.03 | 0.06 | 0.03 |
| 2024-05-08 | 2024-05-09 | 1 | south (held out) | 0.05 | 0.0 | 0.1 | 1.00 | 0.28 | 0.44 | 0.28 |
| 2024-05-08 | 2024-05-14 | 6 | north (rule chosen here) | 0.84 | 10.4 | 13.6 | 0.55 | 0.42 | 0.48 | 0.31 |
| 2024-05-08 | 2024-05-14 | 6 | south (held out) | 0.94 | 43.8 | 79.2 | 0.87 | 0.48 | 0.62 | 0.45 |
| 2024-05-20 | 2024-05-19 | -1 | north (rule chosen here) | 0.98 | 3.0 | 8.4 | 0.83 | 0.30 | 0.44 | 0.28 |
| 2024-05-20 | 2024-05-19 | -1 | south (held out) | 0.63 | 0.7 | 9.7 | 0.96 | 0.07 | 0.14 | 0.07 |
| 2024-06-01 | 2024-06-03 | 2 | north (rule chosen here) | 1.00 | 3.6 | 7.1 | 0.77 | 0.39 | 0.52 | 0.35 |
| 2024-06-01 | 2024-06-03 | 2 | south (held out) | 0.89 | 2.2 | 10.2 | 0.84 | 0.18 | 0.30 | 0.17 |
| 2024-06-13 | 2024-06-13 | 0 | north (rule chosen here) | 0.27 | 0.1 | 0.2 | 0.55 | 0.43 | 0.49 | 0.32 |
| 2024-06-13 | 2024-06-13 | 0 | south (held out) | 0.35 | 0.3 | 1.4 | 0.80 | 0.14 | 0.24 | 0.14 |

## Does the choice of optical threshold matter? (8 May radar, 14 May optical, south)

| mndwi_threshold | reference_km2 | precision | recall | f1 |
|---|---|---|---|---|
| -0.1 | 96.4 | 0.91 | 0.41 | 0.57 |
| 0.0 | 79.2 | 0.87 | 0.48 | 0.62 |
| 0.1 | 64.4 | 0.81 | 0.55 | 0.65 |
| 0.2 | 51.3 | 0.72 | 0.62 | 0.66 |

## What each part of the rule adds (8 May radar, 14 May optical)

| rule | false_flood_2_april_km2 | f1_north | precision_south | recall_south | f1_south |
|---|---|---|---|---|---|
| dark on the day, no comparison | 13.6 | 0.47 | 0.83 | 0.14 | 0.24 |
| dark, and darker than the dry season | 0.8 | 0.34 | 0.94 | 0.12 | 0.21 |
| the same, grown into weaker darkening | 2.0 | 0.48 | 0.87 | 0.48 | 0.62 |

## Rules tried in the north

| water_vv_db | min_drop_db | min_patch_px | grow_drop_db | f1_north | false_flood_km2 | allowed |
|---|---|---|---|---|---|---|
| -16 | 2.0 | 25 | 2.5 | 0.459 | 1.84 | True |
| -16 | 2.0 | 10 | 3.0 | 0.458 | 1.76 | True |
| -15 | 2.0 | 25 | 3.0 | 0.455 | 1.99 | True |
| -17 | 2.0 | 10 | 2.5 | 0.452 | 1.54 | True |
| -16 | 2.0 | 25 | 3.0 | 0.445 | 1.11 | True |
| -17 | 2.0 | 25 | 2.5 | 0.442 | 0.90 | True |
| -16 | 3.0 | 10 | 2.5 | 0.441 | 1.85 | True |
| -17 | 2.0 | 10 | 3.0 | 0.438 | 0.71 | True |
| -18 | 3.0 | 10 | 2.0 | 0.438 | 0.63 | True |
| -17 | 2.0 | 50 | 2.0 | 0.433 | 0.13 | True |
| -14 | 2.0 | 50 | 3.0 | 0.433 | 1.84 | True |
| -17 | 3.0 | 25 | 2.0 | 0.431 | 1.09 | True |
| -14 | 3.0 | 10 | 3.0 | 0.430 | 1.49 | True |
| -18 | 2.0 | 10 | 2.5 | 0.430 | 0.92 | True |
| -17 | 3.0 | 10 | 2.5 | 0.430 | 0.84 | True |
| -16 | 3.0 | 50 | 2.0 | 0.429 | 0.08 | True |
| -16 | 2.0 | 50 | 2.5 | 0.429 | 1.06 | True |
| -17 | 2.0 | 25 | 3.0 | 0.426 | 0.29 | True |
| -15 | 3.0 | 50 | 2.0 | 0.425 | 1.57 | True |
| -15 | 2.0 | 50 | 3.0 | 0.423 | 1.35 | True |
| -15 | 3.0 | 10 | 3.0 | 0.423 | 1.08 | True |
| -16 | 3.0 | 10 | 3.0 | 0.421 | 0.72 | True |
| -17 | 3.0 | 50 | 2.0 | 0.419 | 0.07 | True |
| -18 | 2.0 | 25 | 2.0 | 0.418 | 0.10 | True |
| -14 | 3.0 | 25 | 2.5 | 0.417 | 1.74 | True |
| -15 | 3.0 | 25 | 2.5 | 0.415 | 1.62 | True |
| -16 | 3.0 | 25 | 2.5 | 0.415 | 0.89 | True |
| -17 | 2.0 | 50 | 2.5 | 0.415 | 0.10 | True |
| -16 | 2.0 | 50 | 3.0 | 0.414 | 0.45 | True |
| -18 | 2.0 | 10 | 3.0 | 0.413 | 0.31 | True |
| -18 | 3.0 | 10 | 2.5 | 0.412 | 0.06 | True |
| -18 | 2.0 | 50 | 2.0 | 0.411 | 0.10 | True |
| -17 | 3.0 | 10 | 3.0 | 0.408 | 0.23 | True |
| -14 | 3.0 | 50 | 2.5 | 0.408 | 0.92 | True |
| -18 | 3.0 | 25 | 2.0 | 0.404 | 0.06 | True |
| -17 | 3.0 | 25 | 2.5 | 0.402 | 0.40 | True |
| -16 | 3.0 | 50 | 2.5 | 0.401 | 0.04 | True |
| -14 | 3.0 | 25 | 3.0 | 0.399 | 0.89 | True |
| -15 | 3.0 | 50 | 2.5 | 0.399 | 0.69 | True |
| -18 | 2.0 | 25 | 2.5 | 0.398 | 0.08 | True |
| -18 | 3.0 | 50 | 2.0 | 0.396 | 0.06 | True |
| -17 | 2.0 | 50 | 3.0 | 0.395 | 0.09 | True |
| -15 | 3.0 | 25 | 3.0 | 0.394 | 0.73 | True |
| -16 | 3.0 | 25 | 3.0 | 0.393 | 0.19 | True |
| -18 | 3.0 | 10 | 3.0 | 0.390 | 0.04 | True |
| -18 | 2.0 | 50 | 2.5 | 0.390 | 0.08 | True |
| -17 | 3.0 | 50 | 2.5 | 0.389 | 0.04 | True |
| -14 | 3.0 | 50 | 3.0 | 0.386 | 0.52 | True |
| -17 | 3.0 | 25 | 3.0 | 0.378 | 0.06 | True |
| -15 | 3.0 | 50 | 3.0 | 0.377 | 0.37 | True |
| -18 | 2.0 | 25 | 3.0 | 0.377 | 0.07 | True |
| -18 | 3.0 | 25 | 2.5 | 0.376 | 0.03 | True |
| -16 | 3.0 | 50 | 3.0 | 0.374 | 0.03 | True |
| -18 | 2.0 | 50 | 3.0 | 0.368 | 0.07 | True |
| -18 | 3.0 | 50 | 2.5 | 0.367 | 0.03 | True |
| -17 | 3.0 | 50 | 3.0 | 0.364 | 0.03 | True |
| -18 | 3.0 | 25 | 3.0 | 0.351 | 0.02 | True |
| -18 | 3.0 | 50 | 3.0 | 0.340 | 0.02 | True |
| -14 | 2.0 | 10 | 2.0 | 0.488 | 11.58 | False |
| -16 | 2.0 | 10 | 2.0 | 0.484 | 6.03 | False |
| -15 | 2.0 | 10 | 2.0 | 0.482 | 8.96 | False |
| -14 | 2.0 | 10 | 2.5 | 0.481 | 5.82 | False |
| -14 | 2.0 | 25 | 2.0 | 0.477 | 9.37 | False |
| -15 | 2.0 | 25 | 2.0 | 0.475 | 7.34 | False |
| -15 | 2.0 | 10 | 2.5 | 0.472 | 4.10 | False |
| -14 | 2.0 | 10 | 3.0 | 0.471 | 3.93 | False |
| -16 | 2.0 | 25 | 2.0 | 0.471 | 4.04 | False |
| -16 | 2.0 | 10 | 2.5 | 0.470 | 3.05 | False |
| -14 | 3.0 | 10 | 2.0 | 0.470 | 8.71 | False |
| -17 | 2.0 | 10 | 2.0 | 0.468 | 4.37 | False |
| -14 | 2.0 | 25 | 2.5 | 0.467 | 3.79 | False |
| -15 | 3.0 | 10 | 2.0 | 0.465 | 4.81 | False |
| -16 | 3.0 | 10 | 2.0 | 0.465 | 4.59 | False |
| -15 | 2.0 | 25 | 2.5 | 0.464 | 2.96 | False |
| -15 | 2.0 | 10 | 3.0 | 0.463 | 2.75 | False |
| -14 | 2.0 | 25 | 3.0 | 0.459 | 2.69 | False |
| -17 | 2.0 | 25 | 2.0 | 0.458 | 2.66 | False |
| -17 | 3.0 | 10 | 2.0 | 0.457 | 2.68 | False |
| -14 | 2.0 | 50 | 2.0 | 0.454 | 6.37 | False |
| -14 | 3.0 | 10 | 2.5 | 0.449 | 3.19 | False |
| -15 | 2.0 | 50 | 2.0 | 0.447 | 4.42 | False |
| -18 | 2.0 | 10 | 2.0 | 0.445 | 2.23 | False |
| -16 | 2.0 | 50 | 2.0 | 0.444 | 2.25 | False |
| -14 | 2.0 | 50 | 2.5 | 0.443 | 2.70 | False |
| -14 | 3.0 | 25 | 2.0 | 0.442 | 4.19 | False |
| -15 | 3.0 | 10 | 2.5 | 0.442 | 2.01 | False |
| -16 | 3.0 | 25 | 2.0 | 0.441 | 2.15 | False |
| -15 | 3.0 | 25 | 2.0 | 0.441 | 4.07 | False |
| -15 | 2.0 | 50 | 2.5 | 0.435 | 2.08 | False |
| -14 | 3.0 | 50 | 2.0 | 0.433 | 2.20 | False |

## Quality checks

| check | ok | severity | detail |
|---|---|---|---|
| s1_all_dates_read | True | error | 14 of 14 dates |
| s2_all_dates_read | True | error | 8 of 8 dates |
| radar_gaps_2024-01-21 | True | error | 0.025% of the floodplain has no radar value |
| radar_gaps_2024-02-02 | True | error | 0.018% of the floodplain has no radar value |
| radar_gaps_2024-02-14 | True | error | 0.027% of the floodplain has no radar value |
| radar_gaps_2024-02-26 | True | error | 0.025% of the floodplain has no radar value |
| radar_gaps_2024-03-09 | True | error | 0.019% of the floodplain has no radar value |
| radar_gaps_2024-03-21 | True | error | 0.032% of the floodplain has no radar value |
| radar_gaps_2024-04-02 | True | error | 0.021% of the floodplain has no radar value |
| radar_gaps_2024-04-14 | True | error | 0.030% of the floodplain has no radar value |
| radar_gaps_2024-04-26 | True | error | 0.025% of the floodplain has no radar value |
| radar_gaps_2024-05-08 | True | error | 0.028% of the floodplain has no radar value |
| radar_gaps_2024-05-20 | True | error | 0.013% of the floodplain has no radar value |
| radar_gaps_2024-06-01 | True | error | 0.025% of the floodplain has no radar value |
| radar_gaps_2024-06-13 | True | error | 0.033% of the floodplain has no radar value |
| radar_gaps_2024-06-25 | True | error | 0.030% of the floodplain has no radar value |
| dry_season_is_stable | True | error | median VV outside the floodplain moves 0.35 dB between baseline dates |
| classes_valid | True | error | [0, 1, 2, 255] |
| no_flood_outside_the_floodplain | True | error | flood pixels outside: 0 |
| little_flood_before_the_flood | True | error | 2.0 km2 on the pre-flood date |
| h3_area_matches_raster_radar | True | error | 5887.5 ha and 5887.5 ha |
| h3_people_match_raster_radar | True | error | 2817 and 2817 |
| h3_area_matches_raster_optical | True | error | 10663.6 ha and 10663.6 ha |
| h3_people_match_raster_optical | True | error | 11245 and 11245 |
| h3_area_matches_raster_either | True | error | 11677.3 ha and 11677.3 ha |
| h3_people_match_raster_either | True | error | 11497 and 11497 |
| no_person_lost_on_the_grid | True | error | 246502 people |
| enough_mapped_facilities | False | warning | only 12 facilities are on open maps here |
