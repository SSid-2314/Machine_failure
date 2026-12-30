# MachinaIQ

A self-hosted, single-team dashboard for hourly machine failure forecasting. It comes with real compressor readings and trains on your computer. There are no paid APIs, cloud accounts or GPU requirements. The original PDM Intelligence simulation is available separately and is independent of this application.

## Run on Windows

1. Extract the ZIP. Open the extracted MachinaIQ folder in VS Code or File Explorer.
2. Install 64-bit Python 3.12 with Python on PATH. Double-click **run_windows.bat**. Internet access is needed for the first dependency installation.
3. Leave the terminal open. Visit http://127.0.0.1:8000 if the browser does not open. The first forecast takes a few seconds while models train. Stop with Ctrl+C.
4. Select **Replay 48h alert**. At 04:00 on July 14 the logistic model generated an alert. Open **Model results** to inspect both that warning and the false one on July 21. Switch to 24 hours to see the missed event. The default view is a historical example on July 15.
5. Select **Work order** to record an inspection. **Work orders** contains your log and an editable cost scenario. **Print report** uses the browser's print or Save as PDF function for the selected view. **Scores CSV** exports logistic and anomaly scores on the test period.

### Manual setup in PowerShell

Run from the directory containing app.py. If Windows lacks the py launcher, substitute python for py -3.12 when creating the environment.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe launch.py
```

### Linux or macOS

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

## Forecasting and evaluation

- The original benchmark uses one compressor, four documented air leaks and a time split with two training events, one validation event and one test event. See DATA.md. Predictions are research outputs. Keep human review in place and do not use them to control machinery.
- At completed hour t, the positive class means at least one onset in (t, t + h]. The model sees only data up to t. Each horizon has its own class-balanced logistic regression and random forest. Scores are uncalibrated. API and CSV values use 0–1. Dashboard values use 0–100. Never interpret a 70 score as a 70% chance of failure.
- Each sensor contributes current value, three-hour mean, one-hour change and six-hour standard deviation. Feature windows touching missing, failure or offline hours remain unscored. Gaps are visible. Training features set the scaler. Thresholds come from the validation set. Labels crossing the next split are excluded.
- The model results page covers the full test period, even during replay. The two-consecutive-highs rule and 12-hour cooldown apply to the alert log. The overview badge shows a single current threshold comparison. Hourly precision and recall count individual hours. Event metrics use alert timestamps. Eligible onsets have their full preceding horizon inside the test period and at least h−1 hours of follow-up. Offline periods can cause missed events. The signed drivers are standardized feature values multiplied by logistic coefficients, in log odds.
- Isolation Forest learns the training distribution separately, including any unmarked anomalies. A high outlier score alone does not establish failure. The app omits supervised forecasts when there are no usable training positives and negatives or too little follow-up. No remaining-life claim is made for MetroPT-3.
- **Measured 48-hour example** — In 1,101 evaluated test hours, 22 labels were positive. The logistic model alerted before the one eligible leak and gave one false alert. Hourly precision was 0.154, recall 0.091 and average precision 0.114. On the 24-hour task both classifiers missed the leak. The 48-hour result is illustrative and was selected for replay after evaluation. It cannot establish field reliability.

### Run training separately

Use the environment's Python. On Windows replace python with .\.venv\Scripts\python.exe when the environment is inactive.

```sh
python train.py
python train.py --csv machine.csv --out reports/my_machine
python -m unittest discover -s tests -v
```

The first command recreates the benchmark inside reports/. The ZIP includes reference outputs in benchmark/. In results.json the first model per horizon is logistic regression and the second is random forest. scores.csv also includes test rows without complete future follow-up, which are excluded from metrics. Empty scores indicate invalid windows. Data is stored in SQLite, and deterministic models are fit on demand and cached in memory for up to four assets. The application never accepts serialized model uploads.

## Add your own equipment

Choose **Add machine** and provide a unique name and one CSV per asset. You can also download the included example from the import dialog. A re-upload uses generic 60/20/20 splits. Use the built-in machine to reproduce the fixed MetroPT dates.

```csv
timestamp,temp_c,current_a,vibration_rms,failure,offline
2026-10-03T14:00:00Z,52.4,4.2,0.91,0,0
2026-10-03T15:00:00Z,54.1,4.6,1.04,0,0
2026-10-03T16:00:00Z,58.5,5.3,1.35,1,1
2026-10-03T17:00:00Z,,,,0,1
```

This short format illustration is not training data. Supply 240–30,000 rows and at most 30,000 total hourly slots. Use a UTF-8 CSV under 8 MB, an unquoted header, unique whole-hour timestamps, one to sixteen numeric sensors and optional 0/1 flags. Use ASCII letters, numbers and underscores for column names, starting with a letter. All times are converted to UTC for uploads, and naive timestamps are assumed UTC. Use the end of each completed interval. Record failure=1 once at onset. Mark downtime with offline=1. Include all known events even if their sensor values are missing. The pipeline assumes that an hour without a reported failure has no onset, including gaps. Blank measurements remain missing. Do not include model outputs, IDs, fault labels, work-order numbers or future information among sensors.

The split is chronological 60% training, 20% validation and 20% testing by elapsed hours. Provide at least 80, 20 and 10 complete windows respectively and many independent failures before interpreting a result. To retrain on newer history, export readings, correct labels, then import a new named version. Keep an unseen future period for final assessment.

## Raspberry Pi or other hourly sender

The API accepts one completed hour per request for an uploaded asset. Find the ID at http://127.0.0.1:8000/api/assets. Asset 1 is read-only for telemetry. Save a JSON object as reading.json with the exact sensor names from your training CSV and a timestamp strictly after the latest row.

```json
{"timestamp":"2026-10-03T18:00:00Z","sensors":{"temp_c":51.2,"current_a":4.1,"vibration_rms":0.85},"failure":false,"offline":false}
```

```sh
python send_reading.py 2 reading.json
python send_reading.py 2 reading.json --server https://your-internal-host.example
```

Replace the ID, timestamp, sensor values and host with yours. The sender uses the standard library only. Run it from the device that prepares your hourly summaries. Check the units and aggregation method before sending. It posts to /api/assets/{id}/reading with X-Machina set to 1. It reads MACHINA_PASSWORD from the environment when enabled. Full schemas are at /docs. For other write requests add the same custom header. The overview follows the latest uploaded readings every 60 seconds when **Latest** is selected. Append keeps the original split dates and fitted models. Missing hours interrupt scoring. The sender does not directly control sensors, operate machinery or send external messages.

## Docker and hosting

Run the following in the folder with compose.yaml using Docker Compose v2.

```sh
docker compose up -d --build
docker compose logs -f
```

Visit http://127.0.0.1:8000. Stop with docker compose down. The records volume persists across restarts. For a non-Docker run the database is storage/plant.sqlite.

**Access controls** — The default is for local use on loopback only. Before remote access, create a private .env alongside compose.yaml containing MACHINA_PASSWORD with a long unique value. Compose reads it when starting the service. Use operator as the username. For a direct Python launch, set the environment variable in your shell instead. Use an HTTPS reverse proxy or a private network with authenticated access. Limit request size and rate at the proxy. Do not expose the development port directly. Keep one worker per instance, restrict uploads to trusted operators and back up the database. This pilot shares one account and one dataset store. Multi-tenant permissions, notifications, automated retraining, drift monitoring and production availability controls remain future work.

## Source map

| Path | Purpose |
| --- | --- |
| app.py | FastAPI endpoints, access control, SQLite and work orders |
| engine.py | Feature generation, forecasting, anomaly scoring and evaluation |
| web/ | Responsive HTML, JavaScript and CSS with local SVG plots |
| train.py | Batch training and reproducible metrics |
| prepare_metro.py | Rebuild the hourly dataset |
| send_reading.py | Post observations from a laptop, Pi or gateway |
| tests/ | Model, API and persistence checks |
| benchmark/ | Reference model outputs and metrics |
| DATA.md | Source, attribution, transformations and time conventions |
