#!/usr/bin/env bash
# Prepare a competition demo on the Docker stack (all data FICTIONAL and SIMULATED).
#   KS_DEMO_PASSWORD='Choose-a-demo-pass1' ./scripts/demo.sh          # seed + 36 h history
#   KS_DEMO_PASSWORD=... ./scripts/demo.sh --live                       # ...and keep sending
set -euo pipefail
cd "$(dirname "$0")/.."
: "${KS_DEMO_PASSWORD:?Set KS_DEMO_PASSWORD (8+ chars, letters and numbers)}"
COMPOSE=${COMPOSE:-docker compose}

$COMPOSE exec -T -e KS_DEMO_PASSWORD="$KS_DEMO_PASSWORD" api \
  python -m app.cli seed-demo --write-sim-config /tmp/sim-devices.json --api-url http://localhost:8000
$COMPOSE exec -T api python /simulator/kavusalama_sim.py --config /tmp/sim-devices.json \
  --backfill-hours 36 --backfill-step-minutes 60
if [[ "${1:-}" == "--live" ]]; then
  $COMPOSE exec -d api python /simulator/kavusalama_sim.py --config /tmp/sim-devices.json --live --interval 60
  echo "Live simulator started (every 60 s)."
fi
echo "Open http://localhost:8080 and sign in as demo-farmer@example.com with KS_DEMO_PASSWORD."
