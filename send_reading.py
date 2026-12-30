"""Post one completed hour of measurements. Uses only the standard library."""

from urllib.request import Request, urlopen
from urllib.error import HTTPError
from pathlib import Path
import argparse, base64, json, os


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("asset", type=int)
    parser.add_argument("reading", type=Path, help="Path to JSON body. See README.md")
    parser.add_argument("--server", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    headers = {"Content-Type": "application/json", "X-Machina": "1"}
    password = os.environ.get("MACHINA_PASSWORD")
    if password:
        headers["Authorization"] = (
            "Basic " + base64.b64encode(("operator:" + password).encode()).decode()
        )
    payload = args.reading.read_bytes()
    req = Request(
        f"{args.server.rstrip('/')}/api/assets/{args.asset}/reading",
        data=payload,
        headers=headers,
    )
    try:
        with urlopen(req, timeout=60) as response:
            result = json.load(response)
    except HTTPError as e:
        raise SystemExit(f"{e.code} {e.read().decode()}")
    print({k: result[k] for k in ["when", "ready", "anomaly", "risk"]})


if __name__ == "__main__":
    main()
