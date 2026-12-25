# Garissa flood radar: what was under water in April and May 2024, from open satellite data

By Matiwos Desalegn ([matidata.ethioneural.com](https://matidata.ethioneural.com/)). MIT licensed.

In April and May 2024 the Tana River flooded the land around Garissa, Kenya. This project maps
the flood from free Sentinel-1 radar images, which see through cloud, and measures the cropland,
people and health facilities in or near the water. Then it checks the radar map against a
different satellite and against the United Nations' own maps, and says plainly how much the radar missed.

![Captioned slideshow of the project's maps and results](docs/images/walkthrough.gif)

*A [48-second captioned slideshow](docs/video/walkthrough.mp4) made from saved maps and results, not a screen
recording. Also on [YouTube](https://youtu.be/18R85kJ2IpA).*

![Radar before and during the flood](docs/results/radar_before_after.png)

## Results

Land that was under water on at least one image between 26 April and 20 May 2024, all dates added
together, permanent river water not counted. The most on a single day was 57 km² by radar (8 May) and
93 km² by optical (14 May):

| Map | Flooded land | Cropland in water | People in water |
|---|---:|---:|---:|
| Radar alone (Sentinel-1) | 59 km² | 2,259 ha | about 2,800 |
| Optical alone (Sentinel-2) | 107 km² | 3,238 ha | about 11,200 |
| Either one | 117 km² | 3,633 ha | about 11,500 |

- That cropland is **41%** of the 8,821 ha mapped in the floodplain.
- None of the 12 health facilities on open maps was in the water. One hospital was 356 m from it.
- "People in water" means people whose mapped home pixel was flooded, from a population map of
  about 2020. It is an estimate, not a count of people affected.

### How good is the radar map?

The rule was chosen only on the area north of Garissa, then tested on the area to the south,
which holds the town. The reference is a water map from Sentinel-2.

| Radar | Optical | Days apart | Of what radar called flood, optical agreed | Of what optical saw, radar found |
|---|---|---:|---:|---:|
| 8 May | 14 May | 6 | **87%** | **48%** |
| 20 May | 19 May | 1 | 96% | 7% |
| 1 June | 3 June | 2 | 84% | 18% |
| 26 April | 29 April | 3 | 99% | 4% |

**When this radar map says flood, it is usually right. It misses half of the flood at its largest,
and most of what is left afterwards.** Three reasons:

1. Radar cannot see water that stands under trees and tall crops, and this valley is full of both.
2. Late in the flood the water sits in small, narrow patches, close to the 22 m pixel size.
3. On 26 April the flood wave had not reached Garissa yet. Three days later it had. A satellite
   that passes every 12 days can miss the peak, and here it did.

So the radar numbers are a floor, not the answer. Use the "either one" row for exposure.

![Where radar and optical agree](docs/results/radar_optical_agreement.png)

![Flooded land by date](docs/results/flood_by_date.png)

All numbers, every date and every rule that was tried: [docs/results/summary.md](docs/results/summary.md).
The map of every date is a small GeoTIFF in [docs/results/maps/](docs/results/maps/), ready for QGIS.

### Against the United Nations maps

The UN satellite centre, UNOSAT, published its own maps of this flood for
[29 April](https://data.humdata.org/dataset/water-extent-in-garissa-city-and-mororo-village-kenya-as-of-29-april-2024)
and [5 May](https://data.humdata.org/dataset/0562b27f-8bce-4754-bcbe-3ecd8f050cf0) (CC BY-SA). I scored
the finished maps against them on 24 December 2026. Nothing in how the maps are made was changed afterwards.

| Map here | UN map | Area checked | Of what this map called flood, the UN agreed | Of the UN's water, this map found |
|---|---|---:|---:|---:|
| Radar, 8 May | 5 May, from a Pléiades image | 104 km² | **91%** | **50%** |
| Optical, 29 April | 29 April, from the same Sentinel-2 image | 204 km² | 97% | 83% |
| Radar, 26 April | 29 April, from a Sentinel-2 image | 10,122 km² | 24% | 3% |

- **The 8 May row is the independent test:** another satellite, mapped by other people. It says the same as
  the optical check above: the radar map is usually right, and it misses half of the water.
- **The optical row is a weaker test.** Both maps come from one image, so it shows that the two methods
  agree, not that they are right.
- **The 26 April row is very low, and it stays in the table.** The radar passed before the flood did. The
  land that was under water on 29 April still looked dry to the radar on 26 April, and it only turned dark
  in the next image, on 8 May. Most of what the radar did map that day, 6.3 of 8.9 km², is where the UN
  marked cloud in the 29 April image, so its map could not confirm it. This row says little about the
  method, but a lot about relying on a satellite that passes every 12 days.

The full table and how each row was checked: [docs/results/unosat.md](docs/results/unosat.md). `make unosat`
repeats it from the finished maps in [docs/results/maps/](docs/results/maps/).

## How it works

```mermaid
flowchart LR
  subgraph src[Public buckets, no account]
    S1[Sentinel-1 radar<br/>Digital Earth Africa, 14 dates]
    S2[Sentinel-2 optical<br/>8 dates]
    ST[WorldCover, HRSL, Copernicus DEM,<br/>JRC water, Overture]
  end
  C[STAC catalogue<br/>every scene pinned by ETag] --> Z
  S1 & S2 & ST -->|windowed reads| Z[(Zarr cubes<br/>on one 22 m grid)]
  Z -->|Dask| F[Smoothed dB and<br/>dry season average]
  F --> R[Flood rule per date]
  R --> V[Scores against optical<br/>and UNOSAT]
  R --> E[Cropland, people, clinics<br/>H3 cells, DuckDB]
  R --> X[GeoTIFF and GeoParquet]
  V & E --> Q[Quality checks] --> P[Report and maps]
```

**The rule.** A pixel is flood when it is dark in both radar polarisations (VV below -16 dB, VH below
-21 dB) and at least 2 dB darker than its own average over six dry-season dates. The patch must hold
25 pixels or more. Weaker darkening (2.5 dB) counts only where it touches such water. The search
stays inside the floodplain: under 10 m above the nearest river pixel and within 5 km of it.

**What each part adds**, everything else kept the same:

| Rule | False flood on 2 April, before the water came | Found of the optical flood, south |
|---|---:|---:|
| Dark on the day, no comparison | 13.6 km² | 14% |
| Dark, and darker than the dry season | 0.8 km² | 12% |
| The same, grown into weaker darkening that touches it | 2.0 km² | **48%** |

Bare, smooth fields are dark in radar all year, so a single date is not enough. And most of this
flood only dims the signal, because plants stand in it, so sure water has to be allowed to grow.

**What makes the run repeatable.**

- Every radar and optical scene is pinned by size and ETag in [catalog/](catalog/). A changed scene stops the run.
  The background layers are named by version (WorldCover v200, JRC 2021, Overture 2026-12-16.0) but not pinned,
  and Meta publishes the population map only as "latest", so the people counts can move if it is replaced.
- Radar is read on its own pixel grid and never resampled. A file on another grid is refused.
- Each date is written once with a SHA-256. A rerun reads nothing new and gives the same numbers.
- 28 checks run on every build. One is a warning that is worth reading: only 12 facilities are mapped.
- 53 tests, including the whole pipeline on a made-up valley with a planted flood, cloud and gaps.

Design choices and what was rejected: [docs/decisions.md](docs/decisions.md).

## Run it

Python 3.12 or newer. Built and tested on Linux with Python 3.13. No account and nothing to pay.

```bash
make install     # .venv with pinned packages
make test        # no network needed
make unosat      # downloads the two UNOSAT maps (114 MB) and scores the finished maps against them
make run         # reads about 3 GB of scenes and rebuilds every number, map and figure
```

`make run` needs about 5 GB of disk and 8 GB of memory.

A full run from an empty folder took 8 min 27 s here (4 processors, 16 GB): 3 min 5 s reading scenes, 2 min 26 s
repeating the rule search and drawing the report, and the rest mapping, measuring and checking. A second build
in a new folder gave the same pixels, the same flood maps and the same totals. The tests also pass in the container
(`make docker`). The full run itself was done outside the container.

## Limits

- The Sentinel-2 map is a reference, not the truth, and the UN calls its own maps preliminary.
  The Sentinel-2 map counts very wet ground as water, it is blind
  under cloud, and nobody checked any of these maps in the field. Moving its water threshold from -0.1 to 0.2
  moves the 8 May result from 91% and 41% to 72% and 62%.
- I saw the southern scores while comparing three kinds of rule. The final values were picked on the
  north alone, but the choice of method may flatter the southern score a little.
- Cropland is from 2021 and was not checked here. Small farms under trees can be mapped as trees.
- Open maps list 12 health facilities in the whole study area. Small clinics are probably missing,
  so "none in the water" is a statement about the map.
- "Near" is a straight line. This project does not say which places were cut off by road.
- 5 to 6 km² stays "flooded" in June. Part of it is standing water, part may be ploughed or cleared land.

## Data and licences

| Data | Source | Licence |
|---|---|---|
| Sentinel-1 RTC, 22 m | Digital Earth Africa, AWS Open Data | Open with credit. Contains modified Copernicus Sentinel data 2024 |
| Sentinel-2 L2A | Element 84 cloud-optimised files, AWS Open Data | Open with credit. Contains modified Copernicus Sentinel data 2024 |
| Land cover 2021, 10 m | ESA WorldCover v200 | CC BY 4.0 |
| Population, 30 m | Meta and CIESIN, High Resolution Settlement Layer v1.5 | CC BY 4.0 |
| Elevation, 30 m | Copernicus DEM GLO-30 | Free with credit. © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA |
| Permanent water | JRC Global Surface Water 1984-2021 | Free with credit. Source: EC JRC/Google |
| Health facilities | Overture Maps 2026-12-16.0, places and base | CDLA Permissive 2.0, and ODbL 1.0 for © OpenStreetMap contributors |
| UNOSAT flood maps | UNITAR-UNOSAT on HDX | CC BY-SA |

Code: MIT, copyright (c) 2026 Matiwos Desalegn. No source data is stored in this repository.
