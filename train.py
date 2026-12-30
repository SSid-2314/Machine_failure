"""Reproduce results outside the dashboard. Run python train.py --help."""

import argparse, os, json

os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
from pathlib import Path
from engine import Study


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--csv",
        type=Path,
        help="Your own hourly machine CSV. Omit for the original MetroPT splits.",
    )
    p.add_argument("--out", type=Path, default=Path("reports"))
    args = p.parse_args()
    source = args.csv or Path(__file__).parent / "examples/metro.csv"
    s = Study(source.read_text(encoding="utf-8-sig"), metro=args.csv is None)
    args.out.mkdir(parents=True, exist_ok=True)
    pred = s.df.iloc[s.b :][["failure", "offline"]].copy()
    pred["isolation_forest"] = s.anomaly[s.b :]
    for h, values in s.scores.items():
        pred[f"logistic_{h}h"] = values[s.b :]
        pred[f"forest_{h}h"] = s.models[h][1].predict_proba(s.z[s.b :])[:, 1]
        print(h, "h logistic model", s.metrics[h][0])
    pred.iloc[~s.valid[s.b :], 2:] = float("nan")
    pred.to_csv(args.out / "scores.csv")
    summary = {
        "train_end_exclusive": str(s.df.index[s.a]),
        "test_start": str(s.df.index[s.b]),
        "models": ["logistic", "forest"],
        "metrics": s.metrics,
        "anomaly_threshold": s.anomaly_cut,
        "training_events": int(s.events[: s.a].sum()),
        "total_events": int(s.events.sum()),
    }
    (args.out / "results.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False)
    )
    print("Reports saved to", args.out.resolve())


if __name__ == "__main__":
    main()
