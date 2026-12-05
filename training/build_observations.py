"""Gộp 12 CSV UCI → data/observations.parquet với tên cột thống nhất với simulator."""
from pathlib import Path

import pandas as pd

RAW = Path("data/raw")
OUT = Path("data/observations.parquet")
RENAME = {
    "PM2.5": "pm25", "PM10": "pm10", "SO2": "so2", "NO2": "no2", "CO": "co", "O3": "o3",
    "TEMP": "temperature", "PRES": "pressure", "DEWP": "dew_point", "RAIN": "rain",
    "WSPM": "wind_speed",
}
COLUMNS = ["station", "source_datetime", "pm25", "pm10", "so2", "no2", "co", "o3",
           "temperature", "pressure", "dew_point", "rain", "wind_speed"]


def main() -> None:
    files = sorted(RAW.rglob("PRSA_Data_*.csv"))
    assert len(files) == 12, f"Cần 12 file CSV, tìm thấy {len(files)}"
    df = pd.concat((pd.read_csv(f) for f in files), ignore_index=True).rename(columns=RENAME)
    df["source_datetime"] = pd.to_datetime(df[["year", "month", "day", "hour"]])
    # `wd` (hướng gió dạng chữ, 16 hướng) bị bỏ: slide không dùng, wind_speed đã mang
    # thông tin cường độ gió và encode hướng sẽ thêm ~16 cột cho model cây nhỏ.
    df = df[COLUMNS].sort_values(["station", "source_datetime"]).reset_index(drop=True)
    OUT.parent.mkdir(exist_ok=True)
    df.to_parquet(OUT, index=False)
    print(df.shape, df.station.nunique(), df.source_datetime.min(), df.source_datetime.max())
    print(df.isna().mean().round(4).to_string())


if __name__ == "__main__":
    main()
