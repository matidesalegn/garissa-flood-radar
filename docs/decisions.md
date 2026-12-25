# Design decisions

## 1. Keep the radar on its own grid

Digital Earth Africa publishes Sentinel-1 already corrected for terrain, on a 0.0002 degree grid.
Resampling it would blur the edges of small water bodies and change the statistics the rule depends
on. So the analysis grid is a window of that product's grid, and every other layer is moved to it.
`read_aligned` refuses a file whose pixels are off by more than 1% of a pixel.

Near the equator a pixel is about 22.1 by 22.3 m. Areas use the exact ellipsoid size for each row.

## 2. Compare each pixel with its own dry season

Every radar date is from the same track (relative orbit 159, ascending), so the viewing angle is the
same and a pixel can be compared with itself. Six dates from 21 January to 21 March 2024 make the
baseline. January 9 and earlier were left out because the valley also flooded in late 2023.

Without the comparison, the same thresholds call 13.6 km² flooded on 2 April, before the water came:
bare, smooth soil looks like water to a radar.

## 3. Three kinds of rule were compared

| Rule | F1, north | False flood, 2 April | Precision, south | Recall, south |
|---|---:|---:|---:|---:|
| Dark on the day, no comparison | 0.47 | 13.6 km² | 83% | 14% |
| Dark, and darker than the dry season | 0.34 | 0.8 km² | 94% | 12% |
| The same, grown into weaker darkening that touches it | **0.48** | 2.0 km² | 87% | **48%** |

(8 May radar, 14 May optical. Written by `garissa-flood validate`.)

The values inside the rule come from a search over 90 combinations (`make calibrate`), scored on two
date pairs in the north zone only, with at most 2 km² of false flood there on 2 April. Without that
limit the search prefers looser rules that "find" several times more flood before there was any. Three
of the four chosen values are inside the search range. The fourth, `min_drop_db` at 2.0, is the lowest value
tried, so a smaller drop might score better and was not tested.

Some earlier kinds of rule were tried by hand before the pipeline was written, and the southern scores
were visible while doing that. So the held-out score may flatter the method slightly.

## 4. Sentinel-2 as the reference, and what that is worth

Water shows as MNDWI above 0 (green light against short-wave infrared), in clear sky only, with 5
pixels around every cloud and shadow left out. It is a different physical measurement from radar and
sees water between plants much better. It is still a map made by the same author with a threshold, so
`summary.md` shows how the scores move when that threshold moves.

The UNOSAT maps are the outside opinion. Both of their links serve one CC BY-SA package with every map of
the event, so the layers are named one by one in `config/pipeline.yaml`. A name that is missing stops the
run, and no other layer is picked in its place.

For each date the package has two candidates, `FloodExtent` and `WaterExtent`. The score that counts uses
**FloodExtent**, because it makes the same claim as the maps here: water that is not normally there.
WaterExtent is all the water in the image, so the river too. Here the river is cut out with a different map
(JRC), so its edges would not match and would count as misses. That is the reason for the choice, and not
the score: `make unosat` prints both.

For 29 April the analysed area is the one along the Tana and Galana rivers, because the flood layer was
drawn along the same stretch. The package also has a smaller Garissa area, which fits the 160 km² on the
UN's web page, but no flood layer of its own.

## 5. Leave the river out of every score

Permanent water is easy to map and would lift every score. It is removed with two pixels around it,
because the river moves its banks and edge pixels are mixed.

## 6. Population is moved by pixel centre, not resampled

Interpolating a count changes the total. Each 30 m population pixel goes whole to the 22 m pixel that
holds its centre, and a check compares the totals.

## 7. Files, not a database

The outputs are a Zarr cube, a cloud-optimised GeoTIFF and GeoParquet, and DuckDB queries them in
place. The whole study area is 20.6 million pixels and 14 dates. Iceberg, Airflow and a cluster would
add moving parts and prove nothing at this size.

## 8. Left out on purpose

- **Roads and "cut off" places.** That needs a road network and a rule for which flooded roads are
  closed. Straight-line distance to water is reported instead, and named as that.
- **Water under trees from radar.** Flooded forest can brighten the signal. No clear brightening showed
  in the missed pixels around Garissa (their median change on 8 May was a drop of 2.7 dB), so no such class was added.
- **Buildings and roads counts** to compare with the UNOSAT totals. Their analysed area is different
  from this one, so the totals would not be comparable without their files.
