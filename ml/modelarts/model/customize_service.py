"""Huawei ModelArts real-time inference service for KavuSalama insights.

Package layout (ModelArts "model package" convention): model/customize_service.py,
model/config.json and the model code (drying_model.py, copied in by build_package.sh).

Base class: ModelArts documents `customize_service.py` classes deriving from the engine's
serving base class; for the MindSpore engine that is
`from model_service.model_service import SingleNodeService`. Our model is a physical /
statistical model in pure Python, so `_inference` is overridden to call it (the ModelArts
docs advise against overriding `_inference` for neural-network models served by the engine).

STATUS: written from the ModelArts documentation; NOT yet deployed to a live ModelArts
instance. Verify the engine/runtime choice in the console when importing the model.

Request body (application/json):  {"data": {now, criterion_pct, moisture, environment}}
Response: {"model_version", "equilibrium", "drying_forecast"} (see drying_model.run)
"""

import drying_model
from model_service.model_service import SingleNodeService


class KavuSalamaInsightsService(SingleNodeService):
    def _preprocess(self, data):
        # ModelArts passes the parsed JSON body as a dict.
        return data.get("data", data) if isinstance(data, dict) else data

    def _inference(self, data):
        return drying_model.run(data)

    def _postprocess(self, data):
        return data
