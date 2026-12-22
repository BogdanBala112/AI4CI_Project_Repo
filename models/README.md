# Models

Weak-cell detector and temperature forecaster (docs/milestone2-architecture.md, sections 4 and 5).

## Input
* Telemetry windows from InfluxDB (measurement `telemetry`, see `ingestion/README.md`), or directly from simulator runs for offline datasets.
* Ground truth for evaluation: `Fleet.ground_truth()` in the simulator.

## Rules for data (Milestone 2 feedback)
* Splits **by vehicle**: training / validation / test, seeds recorded in `data/README.md`.
* All tuning, model comparison and promotion on **validation** only.
* The test set is generated once, checksummed, and used only by the final evaluation script.

## Next tasks (plan, Weeks 10–11)
1. `datasets.py`: run the simulator in batch mode (`speed_factor: 0`) and build the three splits.
2. Detector: pack-median features → robust z-score baseline → Isolation Forest; compare with the two baselines.
3. Forecaster: XGBoost and LSTM vs persistence, 15-min input, 10-min horizon.
4. Registry: `models/registry/<model>/<version>/` with the model file and `metadata.json` (data, parameters, metrics, git commit).
