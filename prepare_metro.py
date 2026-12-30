"""Rebuild examples/metro.csv from the official ZIP. See DATA.md."""

import sys, hashlib, zipfile
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent
SHA = "aab991a970e58210de853bb8078ce0e63abb4d9412fdc5c79792dae3d8e1721a"
LEAKS = [
    ("2020-04-18 00:00", "2020-04-18 23:59"),
    ("2020-05-29 23:30", "2020-05-30 06:00"),
    ("2020-06-05 10:00", "2020-06-07 14:30"),
    ("2020-07-15 14:30", "2020-07-15 19:00"),
]


def main(path):
    with open(path, "rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA:
            raise SystemExit("Expected the original UCI MetroPT-3 ZIP. Check DATA.md.")
    with zipfile.ZipFile(path) as z:
        data = pd.read_csv(
            z.open("MetroPT3(AirCompressor).csv"),
            parse_dates=["timestamp"],
            index_col="timestamp",
        )
    cols = [
        "TP3",
        "Oil_temperature",
        "Motor_current",
        "DV_eletric",
        "TP2",
        "DV_pressure",
    ]
    g = data[cols].resample("h", closed="left", label="right")
    out = g.mean()
    out.columns = [
        "pressure_bar",
        "oil_temp_c",
        "current_a",
        "load_fraction",
        "inlet_bar",
        "discharge_bar",
    ]
    out["current_sd"] = g.std().Motor_current
    out["pressure_min"] = g.min().TP3
    out.loc[g.size() < 288, :] = float("nan")
    out["failure"] = 0
    out["offline"] = 0
    for start, end in LEAKS:
        event = pd.Timestamp(start).ceil("h")
        out.loc[event, "failure"] = 1
        out.loc[event : pd.Timestamp(end).ceil("h"), "offline"] = 1
    out.to_csv(ROOT / "examples" / "metro.csv", float_format="%.6f")
    print(
        f"{len(data)} observations, {len(out)} hours, {len(out.dropna())} with coverage."
    )


if __name__ == "__main__":
    main(sys.argv[1])
