# Station address and coordinate check

The source's addresses and coordinates are not always right (stations with a
`bš` address, i.e. no house number, typos, coordinates of a different site,
`1E-15` placeholders). [`stations_geocoded.csv`](stations_geocoded.csv)
checks every row of [`history/stations.csv`](../history/stations.csv) against the
official address register (GURS *Register prostorskih enot*, data of
2026-12-12) with the `geocode` CLI:

- `method = address`: the address was geocoded; `gurs_address` is the
  normalised official address, `gurs_lat`/`gurs_lng` the official coordinates of
  its address point and `distance_m` the planar (equirectangular, whole metres)
  distance from the coordinate published by goriva.si. Address points sit on the
  building, station coordinates typically at the pumps, so a few tens of metres
  are normal; hundreds of metres or more mean a wrong coordinate or a wrong
  address (the value shows which of the two to distrust, not which one is right).
- `method = reverse`: the address could not be geocoded (`error` says why:
  `missing house number`, `address not found`, `multiple addresses match`); the
  row instead holds the **nearest** official address to the published
  coordinate, as a suggestion. `distance_m` is then the distance to that
  address, by construction small, and says nothing about the address quality.
- Only `pk`, `name`, `address`, `zip_code`, `lat`, `lng` are copied from
  `history/stations.csv`; join on `pk` for the rest.

The file is UTF-8 CSV with a header row, `\n` line endings, comma separated,
minimal quoting.

As of 2026-12-15: 550 of 604 stations geocoded by address (80 % within 25 m,
median 12 m; 13 stations are more than 500 m off, one has a `1E-15` coordinate),
54 by reverse geocoding (21 of them `bš` addresses).

## Data model

`PK` = primary key, `FK` = foreign key. This is a logical relation: the files are plain CSV, so nothing enforces it. The other fields of `stations.csv` are in [history/README.md](../history/README.md#data-model).

```mermaid
erDiagram
    stations["history/stations.csv"] {
        int `pk` PK
    }
    stations_geocoded["stations_geocoded.csv"] {
        int `pk` PK, FK "stations.pk"
        string name
        string address
        string zip_code
        float lat "as published"
        float lng "as published"
        string method "address or reverse"
        string gurs_address "official address"
        float gurs_lat
        float gurs_lng
        int distance_m
        string error "why the address was not geocoded"
    }

    stations ||--o| stations_geocoded : "address check"
```

## Updating

The file is regenerated **by hand** with
[`scripts/check_addresses.py`](../scripts/check_addresses.py) (needs Python 3.9+
and the `geocode` binary in `PATH`). The GitHub workflow does not run it and does
not need `geocode`, so the file is only as fresh as its last commit.

```
python3 scripts/check_addresses.py            # write geo/stations_geocoded.csv (~15 s)
python3 scripts/check_addresses.py --out X    # write somewhere else
python3 scripts/check_addresses.py --top 30   # list the 30 largest deviations
```
