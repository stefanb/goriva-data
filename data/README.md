# Latest fuel price snapshot for Slovenia

Latest API snapshot from [goriva.si](https://goriva.si), refreshed hourly. The files are described in the [main README](../README.md); for past prices see [history/](../history/README.md).

## Data model

`PK` = primary key, `FK` = foreign key, `UK` = unique. These are logical relations: the files are plain JSON, so nothing enforces them.

```mermaid
erDiagram
    franchise["franchise.json"] {
        int `pk` PK
        string name
        string marker "map icon URL, nullable"
        string marker_hover "map icon URL, nullable"
    }
    fuel["fuel.json"] {
        int `pk` PK
        string code UK "e.g. 95, dizel, KOEL"
        string name
        string long_name
    }
    station["search.json results"] {
        int `pk` PK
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
        string key FK "fuel.code, unique per station"
        decimal value "EUR/l (EUR/kg for CNG, LNG), null = not offered"
    }

    franchise ||--o{ station : "operates"
    station ||--|{ price : "embeds"
    fuel ||--o{ price : "code"
```

`search.geojson` holds the same stations with `prices` flattened to `price_<fuel>` properties and `franchise_name` joined in.
