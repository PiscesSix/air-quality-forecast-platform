# Kết quả mô hình (profile `deploy`)

PM2.5 dự báo 1 giờ tới, đơn vị µg/m³. Fit trên **train** (2013-03 → 2015-12), đánh giá trên valid (2016-01 → 2016-08) và test (2016-09 → 2017-02).


## Tổng thể — valid

| Model | MAE | RMSE | R² |
|---|---|---|---|
| Baseline (pm25_lag_1) | 14.09 | 27.72 | 0.817 |
| Persistence (pm25 tại t) | 8.97 | 18.06 | 0.922 |
| Random Forest | 8.55 | 17.25 | 0.929 |
| Voting | 8.55 | 17.38 | 0.928 |
| Stacking | 8.79 | 17.27 | 0.929 |

## Tổng thể — test

| Model | MAE | RMSE | R² |
|---|---|---|---|
| Baseline (pm25_lag_1) | 18.74 | 36.16 | 0.867 |
| Persistence (pm25 tại t) | 11.36 | 22.92 | 0.947 |
| Random Forest | 10.66 | 21.35 | 0.954 |
| Voting | 10.69 | 21.65 | 0.952 |
| Stacking | 11.10 | 21.96 | 0.951 |

## Thời gian fit và kích thước file (fit trên train)

| Model | Số dòng train | Thời gian fit (s) | joblib (MB, compress=3) |
|---|---|---|---|
| Random Forest | 298080 | 41.3 | 8.5 |
| Voting | 298080 | 88.7 | 17.3 |
| Stacking | 105120 | 64.8 | 10.4 |

## MAE theo trạm — test

| Trạm | Persistence (pm25 tại t) | Random Forest | Voting | Stacking |
|---|---|---|---|---|
| Aotizhongxin | 11.56 | 10.58 | 10.59 | 10.93 |
| Changping | 11.38 | 10.83 | 10.74 | 11.15 |
| Dingling | 9.21 | 10.74 | 11.14 | 11.50 |
| Dongsi | 12.45 | 11.50 | 11.55 | 12.02 |
| Guanyuan | 12.22 | 11.24 | 11.21 | 11.76 |
| Gucheng | 11.67 | 10.91 | 10.80 | 11.36 |
| Huairou | 9.32 | 8.78 | 8.71 | 9.40 |
| Nongzhanguan | 11.82 | 10.77 | 10.83 | 11.20 |
| Shunyi | 11.84 | 10.57 | 10.54 | 10.86 |
| Tiantan | 11.64 | 10.69 | 10.71 | 11.09 |
| Wanliu | 10.76 | 9.91 | 9.91 | 10.27 |
| Wanshouxigong | 12.48 | 11.45 | 11.53 | 11.69 |
