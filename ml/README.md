# KavuSalama AI on Huawei Cloud (ModelArts + MindSpore)

KavuSalama uses AI only where it can be explained and checked, in line with the design
document ("no claim that AI predicts spoilage"). Insights are **estimates** shown next to the
rule-based evaluation; they never change statuses or alerts.

| Component | What it does | Where it runs | Status |
|---|---|---|---|
| Insights model (`services/api/app/integrations/ai/drying_model.py`) | Equilibrium moisture of the store air (ASABE D245 modified Henderson, shelled corn) and drying-time estimate fitted to the batch's own readings | Built into the API (default) **or** as a Huawei ModelArts real-time service | Built-in: tested. ModelArts package: written from the docs, not yet deployed |
| `modelarts/` | ModelArts model package (`model/customize_service.py`, `model/config.json`) wrapping the same model file | Huawei ModelArts | Not yet deployed |
| `mindspore/train_drying_calibration.py` | Learns how drying speed depends on air temperature/humidity across real batches (cold-start estimates) | ModelArts Notebook / training job (MindSpore image) | Not run: needs real data |
| AI assistant (ModelArts Studio / MaaS) | Explains a batch's situation in simple Kiswahili/English, grounded on its data | Huawei ModelArts Studio (CN-Hong Kong) | Optional, off by default |
| Spoilage-risk prediction | – | – | Disabled until validated on labelled real data |

## Deploy the insights model on ModelArts

1. `./modelarts/build_package.sh` (copies `drying_model.py` into `modelarts/model/`).
2. Upload the `modelarts/model/` folder to an OBS bucket in your region.
3. ModelArts → Model Management → Create model → *Template / OBS*: choose the OBS folder; AI
   engine **MindSpore** with a Python 3 runtime (the service class derives from the MindSpore
   engine's `SingleNodeService`; the model itself is plain Python).
4. Deploy → Real-time service. Enable **APP authentication** and copy the service API URL
   and AppCode.
5. API settings:
   ```
   KS_INSIGHTS_PROVIDER=modelarts
   KS_MODELARTS_INSIGHTS_URL=<service API URL>
   KS_MODELARTS_APP_CODE=<AppCode>     # sent as X-Apig-AppCode
   ```
   (Alternatively `KS_MODELARTS_AUTH_TOKEN` = a project-scoped IAM token, valid 24 h.)
6. The batch page shows "Huawei ModelArts" as the provider. If the service fails, the API
   answers with the identical built-in model and labels it "fallback".

## Train the calibration with MindSpore (when real data exists)

```bash
cd services/api && .venv/bin/python -m app.cli export-training-data --out drying_series.jsonl
```

```bash
python ml/mindspore/train_drying_calibration.py --data drying_series.jsonl --out calibration.json
```

Simulated batches are excluded from the export by default and skipped by the trainer. Review
the validation error with extension officers before using any learned weights.
