# Competition demonstration guide (≈ 8 minutes)

All accounts and data in the demo are **fictional**, and device data comes from the
**simulator** (shown as *Majaribio / Simulated* in the app). Say so explicitly to the judges.

## Before the demo

```bash
docker compose up -d --build
```

```bash
KS_DEMO_PASSWORD='Choose-a-demo-pass1' ./scripts/demo.sh --live
```

This creates: administrator, two farmers, one agricultural officer; simulator devices
SIM-001 (drying batch), SIM-002 (stored batch in a humid store), SIM-003 (freshly harvested
wet grain, second farmer); 36 h of history; live readings every 60 s. Open
<http://localhost:8080> on a laptop and on a phone (same network, or the deployed URL).

## Script

1. **Problem (30 s).** Smallholders need dependable moisture information before storage and
   during storage. KavuSalama measures and advises; it does not test for aflatoxins.
2. **Farmer login in Kiswahili (30 s).** Sign in as `demo-farmer@example.com`. Point out the
   language switch (SW/EN) and phone-number login support.
3. **Dashboard (1 min).** Totals, active warnings, devices online, moisture trend with the
   dashed 13.5 % criterion line, the per-batch status ladder (never "safe"), the
   simulated-data notice.
4. **Monitoring (1 min).** Select the drying batch: moisture history falling towards the
   criterion; temperature and humidity as separate charts; continuous vs periodic vs manual
   vs simulated markers; last measurement / last sync; auto-refresh.
5. **Warning workflow (1.5 min).** Alerts → open *"Unyevu wa hewa uko juu kwa muda mrefu"*
   (humidity above 70 % for >12 h). Show explanation, recommended action, triggering
   measurement, rule version. Record a corrective action and press **Nimeona**
   (acknowledge). On **Vifaa / Devices** show the device indicator preview: red LED and
   buzzer before, buzzer off after acknowledging; the ESP32 polls the same state. If SMS is
   configured, show the *SMS* delivery row on the alert (Huawei Cloud Message & SMS).
6. **Moisture assessment (1 min).** *Pima unyevu* → choose the drying batch → enter three
   handheld-meter samples, e.g. 13.0, 13.2, 15.6 (Kett PM650) → the mean meets 13.5 % but one
   sample does not → *"Unyevu unatofautiana kati ya sampuli"*: turn and mix, dry the wettest
   part, re-sample. Then 13.1, 13.3, 13.2 → "criterion met — check other storage
   requirements" (never "safe").
   On the batch page show **Makadirio** (insights): equilibrium moisture of the store air and
   the estimated hours until the criterion, with confidence and the "estimate" label.
   Mention that the same model can run as a Huawei ModelArts real-time service.
7. **Offline and basic phones (2 min).** On the phone, switch on airplane mode: banner
   appears, cached data is labelled with its save time; batch pages open even if never
   visited (prepared after sign-in). *Pima unyevu* → 13.0, 13.2, 15.6 → **Ushauri wa awali —
   bila mtandao**: the advice is computed on the phone from the server's rules and labelled
   provisional. Open an alert → **Nimeona** → *itatumwa ukiwa mtandaoni*. Switch airplane
   mode off → everything syncs (or press *Tuma sasa*); the alert timeline shows "recorded
   offline". Then show **Settings → Tumia SMS bila intaneti** and send commands from a basic
   phone through the SMS gateway (or locally with a signed request, see
   `docs/huawei-cloud.md` §8.1): `HALI`, `KAVU MZ-… 14.6 14.9 15.3`, `SAWA MZ-…`. Mention
   that the ESP32 keeps warning locally (yellow LED, beep, OLED) when the store has no
   network.
8. **Officer + report (1 min).** Sign in as `demo-officer@example.com`: only the shared batch
   is visible; add an inspection note. Reports → CSV export and print layout with the
   criteria source and disclaimer.
9. **Admin + Huawei Cloud (1 min).** `demo-admin@example.com`: Devices (register → key shown
   once), Crop criteria (source citation, *not validated* flag, versioning), audit log.
   Explain the IoTDA path (ESP32 → IoTDA MQTT → data forwarding with token signature → API)
   and its status: implemented against the documentation, awaiting credentials for live
   verification.

## Fallbacks

* No network at the venue: the local Docker stack runs entirely offline.
* Simulator not sending: `docker compose exec api python /simulator/kavusalama_sim.py --config /tmp/sim-devices.json --once -v`
* Trigger offline/stale checks immediately: Admin → Crop criteria → *Run device checks now*.
