# Fuel prices for Slovenia

[![Periodic update](https://github.com/stefanb/goriva-data/workflows/Periodic%20update/badge.svg)](https://github.com/stefanb/goriva-data/actions?query=workflow%3A%22Periodic+update%22)

Fuel price data for Slovenia from [goriva.si](https://goriva.si)

- `data/` – latest raw API snapshots (stations with current prices, fuel types, franchises), refreshed hourly.
  - `data/search.json` – all stations merged from the paginated `search_page_N.json` responses, deduplicated and sorted by `pk`, so its git diff shows only real changes. Use this file rather than the individual pages.
  - `data/search.geojson` – the same stations as a GeoJSON `FeatureCollection` (one Point per station, `id` = `pk`, sorted by `pk`, prices flattened to `price_<fuel>` properties, `franchise_name` joined in, `geometry: null` when the API has no valid location).
- `history/` – **complete price history since 2020-10-01 as CSV** (price change events per station and fuel, stations, franchises). See [history/README.md](history/README.md) for the schema and query examples.

Ministrstvo za gospodarski razvoj in tehnologijo - https://www.rtvslo.si/gospodarstvo/potrosniki-lahko-preverijo-kje-so-cene-goriv-najugodnejse/537438

## Data model

`PK` = primary key (several `PK` fields form a composite key), `FK` = foreign key, `UK` = unique. These are logical relations: the files are plain JSON and CSV, so nothing enforces them. The field shown as `*pk` is named `pk` in the files (Mermaid reserves the bare word).

### Latest snapshot (`data/`)

```mermaid
erDiagram
    franchise["franchise.json"] {
        int *pk PK
        string name
        string marker "map icon URL, nullable"
        string marker_hover "map icon URL, nullable"
    }
    fuel["fuel.json"] {
        int *pk PK
        string code UK "e.g. 95, dizel, KOEL"
        string name
        string long_name
    }
    station["search.json results"] {
        int *pk PK
        int franchise FK "franchise.pk"
        string name
        string address
        string zip_code
        float lat
        float lng
        object prices "fuel code to price"
        string open_hours "free text"
        string direction
        float distance "always null here"
    }
    price["search.json results.prices"] {
        string key PK, FK "fuel.code"
        decimal value "EUR/l (EUR/kg for CNG, LNG), null = not offered"
    }

    franchise ||--o{ station : "operates"
    station ||--|{ price : "embeds"
    fuel ||--o{ price : "code"
```

`search.geojson` holds the same stations with `prices` flattened to `price_<fuel>` properties and `franchise_name` joined in.

### History (`history/`)

```mermaid
erDiagram
    franchises["franchises.csv"] {
        int *pk PK
        string name
    }
    fuels["fuels.csv"] {
        int *pk PK
        string code UK "referenced by the fuel columns"
        string name
        string long_name
    }
    stations["stations.csv"] {
        int *pk PK
        int franchise_pk FK "latest franchise"
        string name
        string address
        string zip_code
        float lat
        float lng
        datetime first_seen FK "snapshots.ts"
        datetime last_seen FK "snapshots.ts, empty = still present"
    }
    snapshots["snapshots.csv"] {
        datetime ts PK "UTC"
        string commit UK "git commit of data/"
        int count "stations reported by the API"
        int pages "result pages fetched"
        int stations "distinct stations"
        int duplicates "stations seen on two pages"
        int changes "price rows emitted"
    }
    prices["prices/YEAR.csv"] {
        datetime ts PK, FK "snapshots.ts"
        int station_pk PK, FK "stations.pk"
        string fuel PK, FK "fuels.code"
        decimal price "empty = not offered"
    }
    daily["daily/YEAR.csv"] {
        date date PK "Europe/Ljubljana"
        int station_pk PK, FK "stations.pk"
        string fuel PK, FK "fuels.code"
        decimal price "empty = not offered"
    }
    station_franchise["station_franchise.csv"] {
        datetime ts PK, FK "snapshots.ts"
        int station_pk PK, FK "stations.pk"
        int franchise_pk FK "franchises.pk"
    }
    stations_geocoded["stations_geocoded.csv"] {
        int *pk PK, FK "stations.pk"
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

    franchises ||--o{ stations : "latest brand"
    franchises ||--o{ station_franchise : "brand as of ts"
    stations ||--|{ station_franchise : "brand changes"
    stations ||--o{ prices : "price changes"
    stations ||--o{ daily : "daily price changes"
    stations ||--o| stations_geocoded : "address check"
    fuels ||--o{ prices : "code"
    fuels ||--o{ daily : "code"
    snapshots ||--o{ prices : "observed in"
    snapshots ||--o{ station_franchise : "observed in"
    snapshots ||--o{ stations : "first and last seen in"
```

`prices`, `daily` and `station_franchise` contain **change events**, not one row per snapshot or day: a value stays valid until the next row for the same key (station and fuel, or station for `station_franchise`). `daily` is derived from `prices`. See [history/README.md](history/README.md) for the exact semantics.
