# Data

Datasets are **not** committed to git (too large). Each person downloads them into `data/raw/`.

| Dataset | Where to get it | Put it in |
|---|---|---|
| Oxford Battery Degradation Dataset | https://ora.ox.ac.uk/objects/uuid:03ba4b01-cfed-46d3-9b1a-7d4a7bdf6fac | `data/raw/oxford/` |
| IVST Changan EV Dataset | See the *Data availability* section of https://doi.org/10.1038/s41467-025-56485-7 | `data/raw/changan/` |

## Splits (filled in Week 10)

| Split | Simulator seeds | Changan vehicle ids | Notes |
|---|---|---|---|
| Training | TBD | TBD | |
| Validation | TBD | TBD | used for all tuning and promotion |
| Test | TBD | TBD | generated once; checksum in `data/test/CHECKSUM`; used only by the final evaluation |
