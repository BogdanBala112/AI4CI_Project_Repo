# Setup guide

How to get the project running on your machine. Takes about 15 minutes the first time.

## 1. Install once

| Tool | Why | Notes |
|---|---|---|
| [Git](https://git-scm.com/) | Version control | |
| [Python 3.11+](https://www.python.org/downloads/) | All services | On Windows tick "Add Python to PATH" |
| [Docker Desktop](https://www.docker.com/products/docker-desktop/) | Kafka, InfluxDB, PostgreSQL | On Windows enable **WSL 2** during install, then restart |

## 2. Get the code and configure

```bash
git clone https://github.com/BogdanBala112/AI4CI_Project_Repo.git
cd AI4CI_Project_Repo
cp .env.example .env          # Windows PowerShell: copy .env.example .env
```

## 3. Start the infrastructure

```bash
docker compose up -d
docker compose ps             # kafka, influxdb, postgres should be "running"/"healthy"
```

Optional Kafka web UI to see the messages: `docker compose --profile tools up -d`, then open http://localhost:8080.
InfluxDB web UI: http://localhost:8086 (user and password from `.env`).

## 4. Python environment

```bash
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
python scripts/check_services.py     # all three should say OK
pytest -q                            # all tests should pass
```

## 5. Run the pipeline

Open two terminals (both with the virtual environment activated):

```bash
# terminal 1
python -m ingestion.run

# terminal 2
python -m simulator.run
```

Without Docker you can still see what the simulator produces:

```bash
python -m simulator.run --dry-run --max-messages 10
```

All settings (fleet size, faults, speed, thresholds) are in `config/config.yaml`.

## 6. Repository layout and who works where

| Folder | Content | Start here |
|---|---|---|
| `common/` | Message schemas, config loading, Kafka helpers | Shared: change schemas only after agreeing with everyone |
| `simulator/` | Battery model, driving profiles, fleet, fault injection | [simulator/README.md](simulator/README.md) |
| `ingestion/` | Checks I1–I5, writers to InfluxDB and PostgreSQL | [ingestion/README.md](ingestion/README.md) |
| `models/` | Weak-cell detector, temperature forecaster, model registry | [models/README.md](models/README.md) |
| `agent/` | Router, safety rules, MCP server, LLM agent | [agent/README.md](agent/README.md) |
| `dashboard/` | React dashboard | [dashboard/README.md](dashboard/README.md) |
| `data/` | Raw datasets (not in git) and generated splits | [data/README.md](data/README.md) |
| `experiments/` | Notebooks and results tables used in the report | |
| `db/` | PostgreSQL schema | |
| `tests/` | Unit tests (`pytest -q`) | |
| `docs/` | RFC, Milestone 2 document, feedback, progress notes | |

## 7. How we work with Git

* `main` must always run. Work on a branch: `git checkout -b simulator/thermal-model`.
* Commit small and often, with clear messages ("Add stuck-probe check" rather than "update").
* Open a pull request into `main`; someone else glances at it before merging.
* Run `pytest -q` before pushing.
* Never commit `.env`, datasets or model files (`.gitignore` already excludes them).

## Troubleshooting

* **`check_services.py` fails for Kafka right after start:** Kafka needs ~30 s. Wait and retry.
* **Port already in use (5432, 8086, 9092):** another PostgreSQL/InfluxDB/Kafka is running locally; stop it or change the port in `docker-compose.yml`.
* **Changed `db/init.sql` but tables did not change:** the schema only runs on a fresh database: `docker compose down -v && docker compose up -d` (this deletes stored data).
