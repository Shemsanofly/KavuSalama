#!/usr/bin/env bash
# Assemble the ModelArts model package: the same drying_model.py the API uses is copied in,
# so the cloud service and the built-in model always give identical results.
set -euo pipefail
cd "$(dirname "$0")"
cp ../../services/api/app/integrations/ai/drying_model.py model/drying_model.py
python3 -c "import json; json.load(open('model/config.json'))"
echo "Package ready in $(pwd)/model - upload the 'model' folder to OBS (see README.md)."
