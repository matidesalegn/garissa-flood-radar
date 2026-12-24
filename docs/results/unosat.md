# The maps against the United Nations' maps

Printed by `garissa-flood unosat` on 24 December 2026, from the maps in [maps/](maps/) and the package that
UNOSAT published for 29 April and 5 May 2024 (CC BY-SA, UNITAR-UNOSAT, code FL20240426KEN).

| map | date | unosat | un_layer | radar_km2 | reference_km2 | checked_km2 | precision | recall | f1 | iou | precision_1px | recall_1px | under_un_cloud_km2 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| radar | 2024-04-26 | 2024-04-29 | flood | 8.93 | 62.50 | 10,122.08 | 0.24 | 0.03 | 0.06 | 0.03 | 0.26 | 0.06 | 6.29 |
| radar | 2024-04-26 | 2024-04-29 | water | 8.93 | 62.70 | 10,122.08 | 0.25 | 0.04 | 0.06 | 0.03 | 0.26 | 0.06 | 6.29 |
| optical | 2024-04-29 | 2024-04-29 | flood | 43.30 | 50.89 | 203.75 | 0.97 | 0.83 | 0.89 | 0.81 | 0.99 | 0.96 | 0.00 |
| optical | 2024-04-29 | 2024-04-29 | water | 43.30 | 50.99 | 203.75 | 0.97 | 0.83 | 0.89 | 0.81 | 0.99 | 0.96 | 0.00 |
| radar | 2024-05-08 | 2024-05-05 | flood | 11.59 | 21.01 | 104.21 | 0.91 | 0.50 | 0.65 | 0.48 | 0.99 | 0.61 | n/a |
| radar | 2024-05-08 | 2024-05-05 | water | 11.59 | 22.02 | 104.21 | 0.96 | 0.50 | 0.66 | 0.49 | 1.00 | 0.61 | n/a |

- `radar_km2` is the flood on the map being scored, also in the optical rows. `reference_km2` is the UN's water.
- `_1px` allows an error of one 22 m pixel. The river is left out everywhere.
- `under_un_cloud_km2` is the part of the map's flood that lies where the UN marked cloud. It changes no score.
  The package has no cloud layer for Garissa on 5 May.

## Which UN layers were used

The two links on the UN's data pages serve the same file (SHA-256 `6409ef50e77b...fe80f7`), with every map of the
event inside. [config/pipeline.yaml](../../config/pipeline.yaml) names each layer:

| Date | Flood | All water | Analysed area |
|---|---|---|---|
| 29 April | `S2_20240429_FloodExtent_AlongTanaRiver_GalanaRiver` | `S2_20240429_WaterExtent_AlongTanaRiver_GalanaRiver` | `S2_20240429_AnalysisExtent_AlongTanaRiver_GalanaRiver` |
| 5 May | `PL_20240505_FloodExtent_Garissa` | `PL_20240505_WaterExtent_Garissa` | `PL_20240505_AnalysisExtent_Garissa` |

The flood rows are the result, for the reason in [decisions.md](../decisions.md), section 4. The all-water rows are here
so the choice can be judged. They are almost the same, and never lower.

## Why the areas are so different

- **10,122 km²** is this whole study area without the river. The UN's 29 April area, along the Tana, covers all of it.
- **204 km²** is the part of the floodplain that was clear of cloud on 29 April. The optical map says nothing elsewhere.
- **104 km²** is the smaller area around the town that the UN mapped from its 5 May image.

Dry land does not change these scores. UN water does, wherever it is: 11.6 of the 62.5 km² is under cloud in this
project's own mask, or outside the floodplain that it searches.

## Why the first row is so low

1. **The water came after the radar image.** In the places where the optical map shows water on 29 April, the radar
   signal on 26 April was within half a decibel of its dry season level. By 8 May it had dropped by about 3 decibels,
   which is what flooding does. (Median of VV and VH over 43.3 km², worked out once from the saved cubes.)
2. **The 29 April image has a lot of cloud.** Of the 8.9 km² the radar mapped on 26 April, 6.3 km² is where the UN
   marked cloud. Its map could not confirm that water, and it counts here as a false alarm.

This project's own optical map gives the same low share for the same dates: the radar found 4% of its water.
