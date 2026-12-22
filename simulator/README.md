# Simulator

Produces the two Kafka streams for a virtual fleet. Formats: `common/schemas.py`.

## What works (v0)
* Per-cell 1RC equivalent-circuit model and lumped thermal model (`battery.py`), placeholder parameters.
* Synthetic driving profiles: idle, cruise, hard acceleration, regen (`profiles.py`).
* Fault injection: one cell's resistance grows gradually after `onset_s` (`fleet.py`). `Fleet.ground_truth()` gives the faulty vehicle and cell, for evaluation only.
* Ops stream with random delays and duplicates (route, speed, weather).
* `Vehicle.apply_command("LIMIT_CURRENT_20" | "LIMIT_CURRENT_30")` reduces the discharge current.

## Next tasks (plan, Weeks 8–9)
1. Calibrate on Oxford: fit the OCV–SOC table and R0/R1/C1 in `battery.py` (notebook in `experiments/`).
2. Replace or mix the synthetic profiles with real Changan profiles.
3. Charging sessions (`CHARGING_START` / `CHARGING_END`) and seasons (ambient temperature).
4. Command webhook: a small FastAPI endpoint that calls `Vehicle.apply_command` while the simulation runs.
5. Fleet of 50 vehicles.
