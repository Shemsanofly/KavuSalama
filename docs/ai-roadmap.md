# AI roadmap (Huawei ModelArts / MindSpore)

> What *is* in use today: explainable **insights** (equilibrium moisture + drying-time
> estimate, optionally served from a ModelArts real-time service), a MindSpore calibration
> script for drying speed, and an optional ModelArts Studio **assistant** that explains a
> batch in plain language. See [`ml/README.md`](../ml/README.md). This page covers the
> separate **spoilage-risk prediction**, which stays disabled.

**Spoilage-risk prediction status: disabled.** The MVP works without AI. `GET /api/v1/ai/status` reports
`enabled: false`. There is no demo or synthetic prediction provider, and none should be added:
predictions from a model trained on arbitrary synthetic labels would look authoritative while
having no scientific validity.

## Intended task

Estimate the likelihood that a stored batch will experience an adverse moisture-related
condition (e.g. moisture re-absorption above the criterion, or a confirmed mould observation)
within the next N days, from validated history:

* measurement series (grain moisture, temperature, RH, data gaps), batch metadata (harvest
  date, storage type, location/region), season;
* **labels from real outcomes**: inspection records by agricultural officers
  (`inspections`), confirmed remeasurements, and — if a laboratory partner is involved —
  aflatoxin test results. KavuSalama itself never produces aflatoxin labels.

## Prerequisites before enabling

1. Data agreement and consent with participating farmers; anonymisation.
2. A labelled dataset from at least one full harvest-to-storage season across sites, with
   label definitions agreed with extension officers / researchers.
3. Baseline: the deterministic rules engine. A model must outperform it on held-out sites
   and seasons (not random splits), with calibration checked.
4. Review of failure modes: false reassurance is worse than false alarms; outputs are framed
   as risk indications that prompt inspection, never as safety statements.

## Pipeline (when data exists)

1. Export features from PostgreSQL (`measurements`, `inspections`, `alerts`) to OBS.
2. Train in **ModelArts** (notebook/training job); a custom **MindSpore** model (e.g. small
   temporal CNN/GRU over hourly series) or gradient-boosted trees as a baseline.
3. Register the model, deploy a real-time inference service, and secure it (IAM token or
   AK/SK request signing — to be implemented in `ModelArtsProvider`).
4. Set `KS_AI_ENABLED=true` and `KS_MODELARTS_ENDPOINT`; display predictions separately from
   rule-based warnings, with model version and evaluation summary, and log every prediction.

## Code

`services/api/app/integrations/ai/provider.py` defines `PredictionProvider`,
`DisabledProvider` (default) and `ModelArtsProvider` (HTTP client skeleton; authentication
deliberately not faked).
