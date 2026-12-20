# Milestone 2: System Architecture and Implementation Plan
**Project:** AI-Enabled Connected Digital Twin Platform for EV Battery Fleet Monitoring  
**Domain:** Energy & EV Battery Fleet Management  


## 1. Problem and Industrial Context
**Problem Addressed:**  
Electric Vehicle (EV) batteries degrade unevenly. A single weak cell with high internal resistance shows rapid voltage drops and excessive localized heating during fast charging or heavy acceleration. Onboard Battery Management Systems (BMS) are reactive: they shut the vehicle down abruptly, and only after a hard safety limit has been crossed. Surface temperature sensors react with a delay, and existing fleet platforms only log data passively.

**Stakeholders:**  
EV Fleet Operators (e.g., logistics companies, public transport), Maintenance Engineers, and Dispatchers.

**Decision / Action Supported:**  
The system acts as a connected digital twin that continuously monitors cell-level health across the fleet. It answers three questions: *which* battery is abnormal (without false alarms), *why* (which cell, and how fast it is heating), and *what to do* before the BMS cuts out. When the risk is high, it intervenes automatically in the simulation with one of a short list of approved actions:
* cap the vehicle's current by 20% or 30%, so the weak cell can cool down without taking the vehicle out of service;
* reschedule a charging session;
* open a maintenance ticket.

The operator sees every decision with a short explanation on the dashboard, can inspect the diagnostics, and can ask the agent follow-up questions.

---

## 2. Data Sources
The simulator is calibrated offline on two real open datasets. During operation, it is the simulator that generates the live data. This lets us inject faults with known ground truth, something real field data cannot provide because it has no fault labels.

### 2.1 Real datasets (offline, used for calibration and validation)

| | IVST Changan EV Dataset ([Liu et al., 2025](https://doi.org/10.1038/s41467-025-56485-7)) | [Oxford Battery Degradation Dataset](https://ora.ox.ac.uk/objects/uuid:03ba4b01-cfed-46d3-9b1a-7d4a7bdf6fac) |
|---|---|---|
| **Type** | Field telemetry from 300 commercial EVs in real traffic | Controlled laboratory ageing of small pouch cells |
| **Structure** | Per-vehicle time series: pack current, multi-cell series voltages, temperature probes, driving and charging states | Per-cell cycling logs using an urban drive-cycle profile, with periodic capacity and OCV characterisation (roughly every 100 cycles) |
| **Relevant features** | Real current profiles (acceleration, regenerative braking, charging); normal spread between cells; seasonal temperature effects | OCV–SOC curve; capacity fade and resistance growth over cycles |
| **Frequency** | Seconds-scale sampling (exact rate to be confirmed in Week 2) | Characterisation checkpoints plus in-cycle time series |
| **Fault labels** | None | Known ageing state at each checkpoint |
| **Used for** | (1) Driving and charging profiles fed to the simulator; (2) cell spread in healthy packs; (3) **held-out vehicles** for checking temperature forecasts against *measured* temperatures | (1) Fitting the battery model (ECM) parameters; (2) ageing curves that drive fault injection (one cell ages faster) |

### 2.2 Simulated streams (online)
The simulator emits two independent streams, each on its own clock. Every record carries the time it happened in the simulation (`timestamp`), so the platform can detect late and out-of-order data.

1. **Battery Telemetry Stream (high frequency, every 10 s per vehicle):**
   * *Structure:* JSON payload with `vehicle_id`, `seq` (message counter, used for de-duplication), `timestamp`, `pack_voltage`, `pack_current`, an array `cell_voltages[]`, and `temperature_probes[]`.
   * *Ingestion:* published continuously to the Apache Kafka topic `ev-telemetry-stream`.
2. **Operations & Environment Stream (asynchronous, low frequency):**
   * *Structure:* JSON payload for discrete events: `vehicle_id`, `event_id`, `timestamp`, `event_type` (`CHARGING_START`, `CHARGING_END`, `ROUTE_ASSIGNED` with dispatch priority, `SPEED_UPDATE`, `WEATHER_UPDATE` with ambient temperature), and `value`.
   * *Ingestion:* published to a separate Kafka topic, `ev-ops-stream`, with random delays, occasional out-of-order delivery and duplicates, to simulate real network latency.
   * *Note:* acceleration is **not** sent as an event. The platform must infer it from `pack_current`, because telling a hard acceleration from a weak cell is one of the core problems (RFC, Challenge 2).

---

## 3. System Architecture

The architecture is event-driven and split into decoupled services, so it can scale and close the feedback loop between the AI and the simulated vehicles.

[![System architecture: EV fleet safety decision pipeline](images/system-architecture.png)](images/system-architecture.png)

*Figure 1. System architecture. Click the image to open it at full size, or see the [PDF version](images/system-architecture.pdf).*

**System boundary:** everything in the diagram is built by us. The Changan and Oxford datasets enter only offline, for simulator calibration and forecaster validation. The only external service is the LLM provider's API. The simulator stands in for the vehicles and their onboard BMS.

**Key design decisions:**

| Component | Choice | Why |
|---|---|---|
| Streaming | Apache Kafka, two topics | Two decoupled streams on independent clocks; replay of past messages; scales for the load-spike test |
| Ingestion | FastAPI (Python) | Same language as the simulator and the models. Validates format and ranges, removes duplicates, and **flags** missing, broken or stuck values instead of guessing them |
| Stream alignment | Latest event per vehicle, max 30 s wait | Each telemetry reading is paired with the most recent event at or before its timestamp. Later events are still stored and correct the context, so live monitoring never waits (RFC Challenge 1) |
| Storage | InfluxDB + PostgreSQL | InfluxDB gives fast sliding-window queries on high-frequency telemetry; PostgreSQL holds relational data (events, decisions, audit log, training sets) and supports incident replay |
| AI engine | Tiered | Simple checks on every reading, models only on suspicious windows, agent only at high risk, which keeps cost and latency low |
| Decision | MCP server + fixed safety rules | The LLM can use only whitelisted, validated tools; the rules take over if its answer is invalid or later than 10 s |
| Feedback | Webhook to the simulator | Closes the loop: the simulator recalculates voltage and heat for the rest of the trip |
| Interface | React dashboard | Fleet status, cell-level detail, decisions with explanations, operator questions to the agent |

### 3.1 Worked example: one event from ingestion to action

The diagram below follows **one** high-risk event through the system: vehicle `EV-017`, which has an injected weak cell (cell 42), is driving uphill on a hot day with a high-priority route. The values are illustrative; the steps, checks and records are the ones the system implements.

```mermaid
sequenceDiagram
    autonumber
    participant SIM as Simulator EV-017
    participant K as Kafka
    participant ING as Ingestion
    participant DB as InfluxDB + PostgreSQL
    participant AI as AI engine
    participant AG as LLM agent
    participant MCP as MCP server
    participant FB as Safety rules

    SIM->>K: telemetry seq 5120 at 14:02:10, pack current 182 A
    K->>ING: deliver record
    Note over ING: Checks I1-I5: schema, ranges,<br/>duplicate seq, stuck probe, alignment
    ING->>DB: reading + flags + aligned context<br/>(route priority HIGH, ambient 31 °C)
    DB->>AI: 15-min window for EV-017
    Note over AI: Simple check: cell 42 sags 48 mV<br/>below pack median, window suspicious
    AI->>AI: Detector: score 0.91, resistance +38 %, flagged 3 windows<br/>Forecaster: 54 °C in 10 min, limit 60 °C
    AI->>DB: predictions + incident INC-0193 opened
    AI->>AG: incident INC-0193, 10 s deadline starts
    AG->>MCP: get_cell_history(EV-017, cell 42)
    MCP-->>AG: resistance rising for 6 days
    AG->>MCP: get_forecast(EV-017)
    MCP-->>AG: 54 °C at +10 min
    AG->>MCP: get_trip_context(EV-017)
    MCP-->>AG: 6 km left, priority HIGH, next charge 15:30
    AG->>MCP: LIMIT_CURRENT_20(EV-017, cell 42, reason)
    Note over MCP: Checks A1-A5: whitelist, parameters,<br/>incident open, vehicle state, deadline
    alt all checks pass (answer after 4.2 s)
        MCP->>SIM: webhook: cap current by 20 %
    else any check fails or no answer within 10 s
        MCP->>FB: reject, with reason
        FB->>SIM: webhook: LIMIT_CURRENT_30 (conservative default)
    end
    SIM-->>MCP: command acknowledged
    MCP->>DB: audit log: tool calls, checks, action, timings
    SIM->>K: following readings: cell 42 peaks at 52 °C, route completed
    K->>ING: deliver
    ING->>DB: outcome stored for INC-0193
```

**Validation checks applied by the application**

| ID | Where | Check | If it fails |
|---|---|---|---|
| I1 | Ingestion, every record | Valid JSON schema and field types | Record rejected and counted |
| I2 | Ingestion, every record | Physical ranges (cell voltage, temperature, current) from the config file | Value kept but flagged `out_of_range` |
| I3 | Ingestion, every record | Duplicate `(vehicle_id, seq)` or `event_id` | Duplicate dropped |
| I4 | Ingestion, every record | Probe stuck (no change while current is high) or missing | Value flagged `stuck` / `missing`, never guessed |
| I5 | Ingestion, every record | Aligned with the latest ops event at or before its timestamp, max 30 s wait | Late event stored and context corrected afterwards |
| A1 | MCP server, every agent action | Tool is on the whitelist; read tools only access the incident's vehicle | Action rejected → safety rules |
| A2 | MCP server, every agent action | Parameters valid: vehicle exists, cell id in range, non-empty reason | Action rejected → safety rules |
| A3 | MCP server, every agent action | Incident still open; only one action per incident | Action rejected → safety rules |
| A4 | MCP server, every agent action | Action fits the vehicle's state, e.g. `RESCHEDULE_CHARGING` only if a charge is planned or running | Action rejected → safety rules |
| A5 | MCP server, every agent action | Answer arrived within 10 s of the incident opening | Safety rules act at the deadline |

**What gets recorded for this event**

| Store | Records | Used by |
|---|---|---|
| InfluxDB | Raw reading with its quality flags; window features; anomaly score per cell; 10-min forecast | Dashboard charts; offline datasets; evaluation |
| PostgreSQL `ops_events` | The aligned ops events (route assignment, weather) | Context replay |
| PostgreSQL `incidents` | `INC-0193`: vehicle, cell, risk inputs, open and close times, final action, outcome (peak temperature, route completed, shutdown or not) | Dashboard decision timeline; system-level metrics |
| PostgreSQL `audit_log` | Prompt and model version; every tool call with its arguments, a summary of the result and a timestamp; result of each check A1–A5; total latency; whether the fallback was used; command acknowledgement | Explanations for the operator; agent metrics; incident replay |

---

## 4. AI Decision Takers
To keep responsibilities separate and latency low, the system uses three AI modules, plus a deterministic safety layer that does not use AI.

1. **Weak-Cell Detector (unsupervised ML):**
   * *Input:* a 15-minute sliding window of `cell_voltages[]` and `pack_current`, together with the quality flags from ingestion.
   * *How it works:*
     * At every current step, it compares each cell's voltage drop with the **pack median** under the same current, which gives an estimate of the cell's resistance *relative* to its neighbours.
     * During hard acceleration every cell's voltage drops together, so subtracting the median removes that dip; only a genuinely weak cell stands out.
     * An **Isolation Forest**, trained on healthy packs, scores these per-cell features. A cell is flagged only if it stays abnormal over several consecutive windows, which suppresses one-off glitches.
   * *Output:* an anomaly score per cell, its estimated relative resistance, and a flag.
   * *Suitability:* real driving data has no fault labels, so the detector must be unsupervised. Isolation Forest is fast and lightweight and works well on a small set of features; the median normalisation handles the acceleration problem directly.
2. **Temperature Forecaster (predictive ML):**
   * *Input:* the last 15 minutes of current, voltage, cell temperature and ambient temperature.
   * *Output:* the predicted temperature of each cell 10 minutes ahead.
   * *Model:* **XGBoost** is the main model: it is fast, robust on tabular features (lags and rolling averages) and runs on CPU. An **LSTM** is trained as a comparison, and we keep whichever performs better on held-out vehicles.
   * *Suitability:* surface temperature probes react late, so a 10-minute forecast gives the system time to act *before* the critical temperature is reached.
3. **Fleet Management Agent (decision maker):**
   * *Input:* high-risk alerts from Models 1 and 2. Through MCP read tools, it also pulls the cell's history, the forecast and the trip context (remaining route, dispatch priority, next charging slot).
   * *Output:* exactly one command from a strict whitelist, with a short justification for the operator: `LIMIT_CURRENT_20`, `LIMIT_CURRENT_30`, `RESCHEDULE_CHARGING`, or `OPEN_MAINTENANCE_TICKET`.
   * *Suitability:* the right action depends on context. A high-priority route with a few kilometres left calls for something different than a vehicle about to fast-charge at the depot. An LLM can weigh this context and explain its choice, and because it is called only at high risk, API costs stay low.
   * *Safety:*
     * The MCP server exposes only the whitelisted tools and validates every parameter.
     * The 10 s deadline is enforced by the backend, not by the LLM.
     * Any invalid answer, timeout or crash triggers the fixed safety rules.
     * The LLM runs with temperature 0 and a pinned model version.
     * Every prompt, tool call and decision is stored in the audit log.

**Router and fixed safety rules (deterministic, no AI):**
* *Simple checks* on every reading flag a window as suspicious, for example when the voltage spread between cells is too large or the temperature rises too fast.
* *High risk* combines the detector's anomaly score with the gap between the forecast temperature and the critical limit. All thresholds live in the configuration file and are tuned on validation data.
* The *safety rules* are a fixed table: for example, if the forecast is very close to the limit, cap the current by 30% immediately; if a flagged vehicle is at a charger, reschedule its charging.
* The same rule table serves as a baseline in the evaluation.

---

## 5. Training and Inference
* **Training (offline):**
  * Models are trained offline in Jupyter notebooks and Python scripts on a team member's machine, never inside the live loop.
  * Training data comes from simulator runs stored in PostgreSQL. The simulator can run faster than real time, so it can produce many vehicle-days of data with injected faults (based on the Oxford ageing curves), each with known ground truth.
  * The real Changan data is used to validate the temperature forecaster.
* **Data splits (training, validation, final test):** every split is made **by vehicle**, never by time step, so no information leaks between them.

  | Split | Simulated fleet | Real Changan vehicles | Used for |
  |---|---|---|---|
  | **Training** (~60 %) | Own seeds; healthy packs and fault type A (gradual resistance growth); mild seasons | Driving and charging profiles for the simulator; simulator calibration | Fitting the models |
  | **Validation** (~20 %) | New seeds; healthy packs and fault type A; mild seasons | Vehicles never used for calibration | **All model selection:** hyperparameters, detector and risk thresholds, XGBoost vs LSTM, agent prompt, model promotion |
  | **Test** (~20 %, untouched) | New seeds; fault type A **and** fault type B (sudden resistance step, never seen before); winter and summer | Vehicles never used for calibration or validation, plus synthetic fault overlays on their healthy trips | **Final results only**, evaluated once |

  * The Oxford dataset is used only for calibration, never for evaluation.
  * The test set is generated **once** (Week 10) from seeds recorded in the config file and stored separately in `data/test/`, with a checksum committed to the repository. Training and tuning code never loads it; only the final evaluation script does.
* **Storage and loading:**
  * Trained models are saved as files: `.pkl` for Isolation Forest and XGBoost, and ONNX for the LSTM.
  * Each model sits in a versioned model registry folder, next to a metadata file that records the training data, its parameters, its metrics and the git commit.
  * The backend loads the version marked as active when it starts.
  * **Promotion:** a new model becomes active only if it performs better than the current one on the **validation** set. The test set plays no part in this decision.
* **Inference (online):**
  * The ML models stay in memory in the backend. They run on sliding windows queried from InfluxDB, but only when the simple checks mark a window as suspicious.
  * Predictions are stored in InfluxDB, so the dashboard and the evaluation see exactly what the system saw.
  * The LLM agent runs on demand: it is called through its API only when the risk is high.

---

## 6. Evaluation
* **Baselines:**
  * *End to end:*
    * **(B1) BMS only:** a run without our system, relying only on hard-coded BMS limits, which shut the vehicle down abruptly.
    * **(B2) Rules only:** the fixed safety rules without the LLM, which shows what the agent adds.
  * *Temperature forecaster:* **persistence**, which assumes that the temperature in 10 minutes equals the temperature now.
  * *Weak-cell detector:* (a) **BMS threshold**, which flags a cell only when it crosses the hard limit; (b) a **naive z-score on raw cell voltages**, without the pack-median comparison, which shows the value of handling acceleration.
* **Evaluation data (see the splits in §5):**
  * **During development (model selection):** only the validation set. All comparisons between model variants and all threshold choices are made here.
  * **Final results:** the untouched test set, run **once** in Week 14 with frozen models, thresholds and prompt, for our system and every baseline alike. It contains:
    * simulated vehicles with faults injected at random cells and times (known ground truth), including a fault type and seasons never seen before;
    * real Changan test vehicles, where the 10-minute forecasts are compared with the temperatures the vehicles actually measured;
    * real healthy trips from the test vehicles with synthetic cell faults overlaid, to test detection on real driving patterns.
  * If anything is changed after the test results are seen, the change and the reason are reported alongside the results.
* **Expected Outputs:** per-cell anomaly scores and 10-minute temperature forecasts, plus a timeline of actions with justifications. The system should throttle vehicles with degrading cells in time, keeping peak temperatures below the critical limit while letting the vehicle finish its route.
* **Metrics:**
  * *Model level:*
    * Forecast RMSE and MAE (°C), compared with persistence.
    * Precision and recall for identifying the correct injected failing cell.
    * **Detection lead time:** how many minutes before the BMS limit the cell is flagged.
    * **False alarms per 1,000 vehicle-hours** on healthy fleets, including aggressive drivers.
  * *System level:*
    * Reduction in peak cell temperature.
    * Number of prevented hard shutdowns.
    * Minutes driven with reduced power.
    * Share of routes completed.
  * *Agent:* share of valid actions, response time (must stay under 10 s), and how often the fallback rules took over.
  * Numeric targets will be set after the first baseline results and recorded in.
* **Failure Scenario (stress test): "Stale Sensor Drift."**
  * *Setup:* the simulator freezes a temperature sensor's output at a normal value while injecting high current into a weak cell.
  * *Detection:*
    * Ingestion flags the probe as **stuck**: its value does not change even though the current is high.
    * The forecaster then stops trusting that probe and uses the heat expected from the current and the cell's estimated resistance.
    * The gap between the expected and the reported temperature raises the risk level.
  * *Result:* the fixed safety rules apply a current cap even if the agent is confused by the stale data or does not answer within 10 s.
  * *Pass criterion:* the cell stays below the critical limit and no hard shutdown occurs.
* **Other stress tests (from the RFC):** lost data, a seasonal temperature change (train on mild weather, test on winter and summer), and a load spike with many more vehicles.

---

## 7. Implementation Plan

W## 7. Implementation Plan

The project runs from Week 8 to Week 14, with the core work finished by Week 13 and Week 14 kept for final evaluation and delivery. We build in vertical slices: one thin working loop first (simulator → Kafka → ingestion → storage), then models, then the agent, so we always have something that runs end to end. Week numbers match the ones used in §2.1 and §6.

### 7.1 Timeline

| Week | Focus | Main tasks | Exit check |
|---|---|---|---|
| **8** | Setup, calibration, simulator v0 | Repo and `docker-compose` (Kafka, InfluxDB, PostgreSQL); config and stream schemas; get Oxford and Changan data, check licences, confirm Changan sampling rate (§2.1); fit ECM on Oxford; simulator for one vehicle with 10 s telemetry to Kafka | All services start with one command; same seed gives same output; healthy voltage curves look plausible next to Oxford |
| **9** | Full simulator and ingestion | Thermal model and fault injection; ops stream with delays, duplicates and out-of-order events; command webhook; ingestion (validation, stuck/missing flags, de-duplication, 30 s alignment) into InfluxDB and PostgreSQL | 50-vehicle fleet streams end to end; duplicates removed; frozen probe flagged as stuck |
| **10** | Data and first models | Generate labelled training sets; split by vehicle and fault type; simple checks and safety-rule table; Weak-Cell Detector (Isolation Forest) and its baselines | Detector runs on a held-out fleet and is compared with both baselines |
| **11** | Forecaster and baseline results | XGBoost and LSTM forecasters, validated on held-out Changan vehicles; persistence baseline; model registry; end-to-end runs of B1 and B2 | Baseline table ready; targets written in §8 |
| **12** | Agent and closed loop | MCP server (read tools, whitelisted actions, validation, 10 s deadline); LLM agent; high-risk router; webhook to simulator; safety-rule fallback; audit log | Injected fault → alert → action → temperature goes down, with no manual steps |
| **13** | Dashboard and stress tests | React dashboard (fleet, cell detail, decisions with explanations, agent questions); four stress tests: Stale Sensor Drift, lost data, seasonal change, load spike | Each stress test has a recorded pass or fail |
| **14** | Final evaluation and delivery | Many-seed runs of B1, B2 and the full system; model, system and agent metrics; fixes; final report; demo script and backup recording | Results table complete; demo runs from a clean start |

### 7.2 Checkpoints

* **End of Week 9:** data pipeline works end to end (simulator → Kafka → ingestion → databases).
* **End of Week 11:** first baseline numbers exist and the targets are set.
* **End of Week 12:** the feedback loop is closed (AI decision changes the simulated vehicle).
* **31 December 2026:** progress checkpoint (§7.3).
* **End of Week 14:** final evaluation and demo.

### 7.3 31 December 2026 progress checkpoint

**Ready on 31 December 2026 (Weeks 8–12):**

| Component or experiment | State on 31 Dec | Evidence in the repository |
|---|---|---|
| Simulator (ECM, thermal model, fault injection, both streams, command webhook) | Working, reproducible with a fixed seed | `simulator/`, `config/`; calibration plots in `notebooks/` |
| Kafka, ingestion (checks I1–I5), InfluxDB and PostgreSQL | Working end to end for a 50-vehicle fleet | `ingestion/`, `docker-compose.yml`; test results in `tests/` |
| Training, validation and test sets | Generated; test set frozen and **not yet evaluated** | `data/README.md` with split seeds; `data/test/CHECKSUM` |
| Weak-Cell Detector vs both baselines | Experiment done **on the validation set** | `experiments/results/detector_validation.md` |
| Temperature Forecaster (XGBoost, LSTM) vs persistence | Experiment done **on the validation set**; winner promoted | `experiments/results/forecaster_validation.md`; `models/registry/` |
| End-to-end B1 (BMS only) vs B2 (rules only) | Experiment done on validation scenarios | `experiments/results/end_to_end_validation.md` |
| MCP server, LLM agent, checks A1–A5, fallback, audit log | Closed loop works; the worked example of §3.1 runs end to end | `agent/`; demo recording linked from the progress note |

**Where to find it:** git tag `checkpoint-2026-12-31`, and the progress note `docs/progress-2026-12-31.md`, which links each item above to its commits and results.

**Remaining before the presentation (Weeks 13–14):**
* React dashboard.
* The four stress tests (Stale Sensor Drift, lost data, seasonal change, load spike).
* Agent metrics: valid-action rate, latency, fallback rate.
* The single final run on the untouched test set for B1, B2 and the full system.
* Final report, demo script and presentation.
