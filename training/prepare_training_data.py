"""observations.parquet → training_features.parquet (dùng forecast_app.features)."""
from pathlib import Path

import pandas as pd

from forecast_app.features import FEATURE_COLUMNS, TARGET, add_features

INPUT = Path("data/observations.parquet")
OUTPUT = Path("data/training_features.parquet")
HORIZON = 1


def main() -> None:
    df = pd.read_parquet(INPUT)
    feats = add_features(df, horizon=HORIZON)
    n0 = len(feats)
    feats = feats.dropna(subset=FEATURE_COLUMNS + [TARGET]).reset_index(drop=True)
    print(f"{n0} → {len(feats)} dòng sau dropna")
    feats[["source_datetime", *FEATURE_COLUMNS, TARGET]].to_parquet(OUTPUT, index=False)


if __name__ == "__main__":
    main()
