"""Calibrate the drying-rate model on real batches with MindSpore (Huawei).

Learns how fast maize dries as a function of the storage air:
    k = exp(w0 + w1 * (T - 25) / 5 + w2 * (RH - 60) / 10)        [1/h]
    M(t) = Me + (M0 - Me) * exp(-k t),  Me = EMC(T, RH) from ASABE D245 (modified Henderson)
The learned weights let KavuSalama estimate drying time for a new batch from its first
reading and the weather (cold start), instead of waiting for several readings.

Input: JSON lines from `python -m app.cli export-training-data` (real, non-simulated batches
by default). Output: calibration.json with the weights and the validation error.

Run on Huawei ModelArts (Notebook or training job with a MindSpore image) or locally:
    pip install mindspore  # Python 3.9-3.11
    python train_drying_calibration.py --data drying_series.jsonl --out calibration.json

STATUS: not run in this repository (MindSpore does not support the repo's Python 3.13 and no
real labelled batches exist yet). The weights are NOT used by the API until they have been
trained on real data and reviewed.
"""

import argparse
import json
import math
import random

import mindspore as ms
import numpy as np
from mindspore import nn, ops

A, N, C = 8.6541e-5, 1.8634, 49.81  # ASABE D245 modified Henderson, shelled corn


def emc_wb(t: float, rh: float) -> float:
    db = (-math.log(1 - rh / 100) / (A * (t + C))) ** (1 / N)
    return db / (100 + db) * 100


def load(path: str):
    rows = []
    for line in open(path, encoding="utf-8"):
        rec = json.loads(line)
        if rec.get("simulated"):
            continue  # never train on simulator output
        t, rh = rec["mean_temperature_c"], rec["mean_relative_humidity_pct"]
        me = emc_wb(t, rh)
        hours, moist = zip(*rec["points"], strict=True)
        m0 = moist[0]
        for h, m in zip(hours[1:], moist[1:], strict=True):
            rows.append([(t - 25) / 5, (rh - 60) / 10, h, m0, me, m])
    return np.array(rows, dtype=np.float32)


class DryingRate(nn.Cell):
    def __init__(self):
        super().__init__()
        self.w = ms.Parameter(ms.Tensor(np.array([-2.5, 0.0, 0.0], np.float32)), name="w")

    def construct(self, x):
        k = ops.exp(self.w[0] + self.w[1] * x[:, 0] + self.w[2] * x[:, 1])
        h, m0, me = x[:, 2], x[:, 3], x[:, 4]
        return me + (m0 - me) * ops.exp(-k * h)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default="calibration.json")
    ap.add_argument("--epochs", type=int, default=2000)
    args = ap.parse_args()

    data = load(args.data)
    if len(data) < 50:
        raise SystemExit(f"Only {len(data)} observations: collect more real batches first.")
    idx = list(range(len(data)))
    random.Random(7).shuffle(idx)
    split = int(len(idx) * 0.8)
    train, val = data[idx[:split]], data[idx[split:]]

    model = DryingRate()
    loss_fn = nn.MSELoss()
    opt = nn.Adam(model.trainable_params(), learning_rate=0.01)

    def forward(x, y):
        return loss_fn(model(x), y)

    grad_fn = ms.value_and_grad(forward, None, opt.parameters)
    x_tr, y_tr = ms.Tensor(train[:, :5]), ms.Tensor(train[:, 5])
    for epoch in range(args.epochs):
        loss, grads = grad_fn(x_tr, y_tr)
        opt(grads)
        if epoch % 200 == 0:
            print(f"epoch {epoch} train_mse {float(loss.asnumpy()):.4f}")

    pred = model(ms.Tensor(val[:, :5])).asnumpy()
    mae = float(np.mean(np.abs(pred - val[:, 5])))
    w = model.w.asnumpy().tolist()
    json.dump({"w": w, "validation_mae_pct": mae, "observations": int(len(data))},
              open(args.out, "w"), indent=2)
    print(f"saved {args.out}: w={w}, validation MAE {mae:.2f} percentage points")


if __name__ == "__main__":
    main()
