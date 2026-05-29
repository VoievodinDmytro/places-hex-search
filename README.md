# Places Hex Search

Adaptive hexagonal grid tool for Google Places API — searches a region efficiently using large hexes in rural areas and small hexes in dense urban zones.

## How it works

Uses a √7 hierarchy of hex levels based on population density:

| Level | Step | Radius | Best for |
|-------|------|--------|----------|
| L0 | 84km | 48km | Empty rural areas |
| L1 | 32km | 18km | Small towns |
| L2 | 12km | 7km | Cities |
| L3 | 4.5km | 2.6km | Dense city centers |

Bottom-up merge: starts at finest grid (L3), merges up to coarser levels where density is low. Dense areas stay fine, rural areas merge to large hexes.

## Usage

1. Generate hex grid:
```
python grid/hex_grid.py
```
Outputs: `data/hex_grid.csv`

2. Run search:
```
python search/search.py
```
Outputs: `data/places_unique.csv`

## Configuration

In `grid/hex_grid.py`:
- `DENSITY_KEEP_L3 = 3000` — ppl/km² to stay at L3 (extreme density)
- `DENSITY_KEEP_L2 = 1200` — ppl/km² to stay at L2
- `DENSITY_KEEP_L1 = 500` — ppl/km² to stay at L1
- `MIN_DENSITY_ACTIVE = 0` — minimum to include hex at all

In `search/search.py`:
- `KEYWORDS` — list of search terms
- `CONFIG_PATH` — path to JSON with `api_key`

## Cost estimate

`total_hexes × len(KEYWORDS) × $0.032`

## Requirements

```
pip install -r requirements.txt
```
WorldPop raster: https://hub.worldpop.org/geodata/summary?id=24777
