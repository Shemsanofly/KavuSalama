# KavuSalama IoT simulator

Development/demo tool that sends **simulated** telemetry through the authenticated device API
(`POST /api/v1/telemetry/measurements`, `X-Device-Key`). Payloads carry `"simulated": true`
and simulator devices are registered with `is_simulator=true`, so every reading is stored and
displayed as simulated. Python 3.10+ standard library only.

```bash
python kavusalama_sim.py --config .sim-devices.json --backfill-hours 36 --live --interval 30
```

`.sim-devices.json` (git-ignored) is written by
`python -m app.cli seed-demo --write-sim-config ../../simulator/.sim-devices.json` in
`services/api`. Scenarios: `drying`, `humid-storage`, `wet-harvest`, `sensor-fault`, `stable`
(`--scenario` overrides). Grain moisture is included every `--moisture-every` readings to
mimic periodic sampling; temperature/humidity are sent every reading. Event ids are
deterministic per timestamp, so re-running a backfill is idempotent.
