"""Hourly, single-asset models. All features use information available at time t."""

from io import StringIO
import re
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score, matthews_corrcoef

HORIZONS = (1, 6, 12, 24, 48, 168)
MAX_ROWS = 30000


def parse(csv):
    if not csv.strip():
        raise ValueError("Empty CSV.")
    header = csv.splitlines()[0].split(",")
    if len(header) != len(set(header)) or any(
        not re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,39}", s) for s in header
    ):
        raise ValueError(
            "Use unique, unquoted column names with letters, digits and underscores."
        )
    df = pd.read_csv(StringIO(csv), dtype=str, nrows=MAX_ROWS + 1)
    if "timestamp" not in df or not isinstance(df.index, pd.RangeIndex):
        raise ValueError("Include timestamp and check each row's field count.")
    ix = pd.to_datetime(
        df.pop("timestamp"), format="ISO8601", utc=True, errors="coerce"
    )
    if ix.isna().any() or (ix.dt.floor("h") != ix).any() or ix.duplicated().any():
        raise ValueError(
            "Use unique ISO timestamps on the hour, e.g. 2026-03-12T13:00:00Z."
        )
    if (
        not 240 <= len(df) <= MAX_ROWS
        or (ix.max().to_pydatetime() - ix.min().to_pydatetime()).total_seconds()
        >= MAX_ROWS * 3600
    ):
        raise ValueError("Supply 240–30,000 hourly rows over at most 30,000 hours.")
    df.index = pd.DatetimeIndex(ix).tz_localize(None)
    for flag in ["failure", "offline"]:
        if flag not in df:
            df[flag] = "0"
        if not df[flag].isin(["0", "1"]).all():
            raise ValueError(f"{flag} must contain 0 or 1.")
        df[flag] = df[flag].astype(int)
    sensors = [c for c in df if c not in ("failure", "offline")]
    if not 1 <= len(sensors) <= 16:
        raise ValueError("Supply 1–16 numeric sensor columns per machine.")
    for c in sensors:
        n = pd.to_numeric(df[c], errors="coerce")
        if (df[c].notna() & n.isna()).any() or n.abs().gt(1e12).any():
            raise ValueError("Invalid measurement in " + c)
        df[c] = n
    df = df.sort_index().asfreq("h")
    df[["failure", "offline"]] = df[["failure", "offline"]].fillna(0).astype(int)
    return df, sensors


def features(df, sensors):
    raw = df[sensors].astype(float).copy()
    raw.loc[(df.failure == 1) | (df.offline == 1)] = np.nan
    return pd.concat(
        [
            raw,
            raw.rolling(3).mean().add_suffix(" · 3h mean"),
            raw.diff(1).add_suffix(" · 1h change"),
            raw.rolling(6).std().add_suffix(" · 6h variation"),
        ],
        axis=1,
    )


def targets(events, h):
    """y[t] includes only onsets strictly after t through t+h, inclusive."""
    cs = np.r_[0, np.cumsum(events)]
    t = np.arange(len(events)) + 1
    return (cs[np.minimum(t + h, len(events))] > cs[t]).astype(int)


def evaluate(y, p, mask, threshold, events, h, start):
    pred = p >= threshold
    actual = y[mask]
    flags = pred[mask]
    pos = int(actual.sum())
    tp = int(np.sum(flags & (actual == 1)))
    n = int(mask.sum())
    # Send one alert after two consecutive highs, with a 12-hour cooldown.
    eligible = pred & mask
    alarms = []
    for t in np.flatnonzero(eligible):
        if t > 0 and eligible[t - 1] and (not alarms or t - alarms[-1] >= 12):
            alarms.append(int(t))
    false = sum(int(y[t] == 0) for t in alarms)
    test_events = np.flatnonzero(
        events
        & (np.arange(len(y)) >= start + h)
        & (np.arange(len(y)) <= len(y) - h)
    )
    leads = [
        max([int(e - a) for a in alarms if 0 < e - a <= h], default=0)
        for e in test_events
    ]
    caught = [v for v in leads if v]
    return dict(
        hours=n,
        positive=pos,
        precision=tp / int(flags.sum()) if flags.any() else None,
        recall=tp / pos if pos else None,
        f1=2 * tp / (pos + int(flags.sum())) if pos else None,
        ap=float(average_precision_score(actual, p[mask])) if 0 < pos < n else None,
        auc=float(roc_auc_score(actual, p[mask])) if 0 < pos < n else None,
        mcc=float(matthews_corrcoef(actual, flags)) if 0 < pos < n else None,
        threshold=float(threshold),
        alarms=len(alarms),
        false=false,
        alert_log=[{"at": a, "hit": bool(y[a])} for a in alarms],
        caught=len(caught),
        events=len(leads),
        lead=float(np.median(caught)) if caught else None,
    )


class Study:
    def __init__(self, csv, metro=False, cuts=None):
        self.df, self.sensors = parse(csv)
        df = self.df
        self.x = features(df, self.sensors)
        self.valid = self.x.notna().all(axis=1).to_numpy()
        self.events = df.failure.to_numpy().astype(bool)
        n = len(df)
        if metro:
            cuts = (
                df.index.get_loc("2020-06-02 00:00"),
                df.index.get_loc("2020-06-23 00:00"),
            )
        self.a, self.b = cuts or (int(n * 0.6), int(n * 0.8))
        i = np.arange(n)
        train = self.valid & (i < self.a)
        val = self.valid & (i >= self.a) & (i < self.b)
        if train.sum() < 80 or val.sum() < 20 or self.valid[self.b :].sum() < 10:
            raise ValueError(
                "Too few complete 6-hour windows. Check gaps and offline markers in each split."
            )
        self.z = np.zeros(self.x.shape)
        self.scaler = StandardScaler().fit(self.x[train])
        self.z[self.valid] = self.scaler.transform(self.x[self.valid])
        self.iforest = IsolationForest(n_estimators=80, random_state=17).fit(
            self.z[train]
        )
        self.anomaly = -self.iforest.score_samples(self.z)
        self.anomaly_cut = float(
            np.nextafter(np.quantile(self.anomaly[val], 0.98), np.inf)
        )
        self.models = {}
        for h in HORIZONS:
            fit = train & (i + h < self.a)
            y = targets(self.events, h)
            if (
                min(np.bincount(y[fit], minlength=2)) < 1
                or (self.b - self.a <= h + 20)
                or (n - self.b <= h + 20)
            ):
                continue
            cal = val & (i + h < self.b)
            if cal.sum() < 20:
                continue
            lr = LogisticRegression(
                C=0.05, class_weight="balanced", max_iter=800, random_state=17
            )
            forest = RandomForestClassifier(
                n_estimators=55,
                min_samples_leaf=5,
                max_depth=8,
                random_state=17,
                class_weight="balanced",
                n_jobs=1,
            )
            for m in [lr, forest]:
                m.fit(self.z[fit], y[fit])
            self.models[h] = (lr, forest)
        self.score()

    def score(self):
        n = len(self.df)
        i = np.arange(n)
        self.scores = {}
        self.metrics = {}
        for h, (lr, forest) in self.models.items():
            y = targets(self.events, h)
            test = self.valid & (i >= self.b) & (i + h < n)
            cal = self.valid & (i >= self.a) & (i + h < self.b)
            preds = [lr.predict_proba(self.z)[:, 1], forest.predict_proba(self.z)[:, 1]]
            self.scores[h] = preds[0]
            self.metrics[h] = []
            for p in preds:
                cut = float(np.quantile(p[cal], 0.98))
                if cut <= 0:
                    cut = 1e-8
                result = evaluate(y, p, test, cut, self.events, h, self.b)
                for alarm in result["alert_log"]:
                    alarm["time"] = str(self.df.index[alarm["at"]])[:16]
                self.metrics[h].append(result)

    def update(self, csv):
        # Append keeps all fit and validation boundaries fixed.
        import copy

        new = copy.copy(self)
        new.df, new.sensors = parse(csv)
        new.events = new.df.failure.to_numpy().astype(bool)
        new.x = features(new.df, new.sensors)
        new.valid = new.x.notna().all(axis=1).to_numpy()
        start = len(self.df)
        extra = np.zeros((len(new.df) - start, self.z.shape[1]))
        good = new.valid[start:]
        if good.any():
            extra[good] = new.scaler.transform(new.x.iloc[start:][good])
        new.z = np.vstack([self.z, extra])
        new.anomaly = np.r_[self.anomaly, -new.iforest.score_samples(extra)]
        new.score()
        return new

    def output(self, at=None, h=24, span=72, sensor=None):
        df = self.df
        at = len(df) - 1 if at is None else at
        if at < self.b or at >= len(df):
            raise ValueError("Choose a timestamp in the test period.")
        if h not in self.models:
            h = next(iter(self.models), None)
        if sensor not in self.sensors:
            sensor = self.sensors[0]
        valid = self.valid[at]
        start = max(self.b, at - span + 1)
        sl = slice(start, at + 1)

        def series(arr):
            return [
                round(float(x), 6) if ok and np.isfinite(x) else None
                for x, ok in zip(arr[sl], self.valid[sl])
            ]

        def date(k):
            return str(df.index[k])[:16]

        reasons = []
        if valid and h:
            coef = self.models[h][0].coef_[0] * self.z[at]
            reasons = [
                dict(name=self.x.columns[j], contribution=float(coef[j]))
                for j in np.argsort(-abs(coef))[:5]
            ]
        return dict(
            start=self.b,
            end=len(df) - 1,
            at=at,
            when=date(at),
            first=date(0),
            split=date(self.a),
            test=date(self.b),
            last=date(-1),
            events=int(self.events.sum()),
            train_events=int(self.events[: self.a].sum()),
            rows=len(df),
            usable=int(self.valid.sum()),
            ready=bool(valid),
            offline=bool(df.offline.iloc[at] or df.failure.iloc[at]),
            sensors=self.sensors,
            sensor=sensor,
            signal=[None if pd.isna(x) else float(x) for x in df[sensor].iloc[sl]],
            readings={
                c: (None if pd.isna(df[c].iloc[at]) else float(df[c].iloc[at]))
                for c in self.sensors
            },
            times=[date(j) for j in range(start, at + 1)],
            history=series(self.scores[h] if h else self.anomaly),
            alerts=[
                date(j) for j in np.flatnonzero(self.events) if self.b <= j < len(df)
            ],
            risk={k: float(p[at]) if valid else None for k, p in self.scores.items()},
            anomaly=float(self.anomaly[at]) if valid else None,
            anomaly_cut=self.anomaly_cut,
            horizon=h,
            metrics=self.metrics,
            reasons=reasons,
        )
