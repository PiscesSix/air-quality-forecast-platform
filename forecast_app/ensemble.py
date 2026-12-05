"""Stacking cho chuỗi thời gian.

`StackingRegressor(cv=TimeSeriesSplit)` của scikit-learn báo lỗi
"cross_val_predict only works for partitions" vì các fold TimeSeriesSplit không phủ hết
dữ liệu (khối đầu tiên không bao giờ nằm trong tập test). Lớp này làm đúng tinh thần
slide: dự báo out-of-fold bằng TimeSeriesSplit (chỉ train bằng quá khứ), meta-model Ridge
học trên các dự báo đó, rồi base model được fit lại trên toàn bộ dữ liệu train.
"""
from __future__ import annotations

import numpy as np
from sklearn.base import BaseEstimator, RegressorMixin, clone
from sklearn.linear_model import Ridge
from sklearn.model_selection import TimeSeriesSplit


class TimeSeriesStackingRegressor(RegressorMixin, BaseEstimator):
    def __init__(self, estimators, final_estimator=None, n_splits=3):
        self.estimators = estimators
        self.final_estimator = final_estimator
        self.n_splits = n_splits

    def fit(self, X, y):
        X = np.asarray(X)
        y = np.asarray(y)
        n = len(X)
        # X phải theo thứ tự thời gian; nếu nhiều trạm thì sort theo thời gian ở caller
        oof = np.full((n, len(self.estimators)), np.nan)
        for tr, te in TimeSeriesSplit(n_splits=self.n_splits).split(X):
            for j, (_, est) in enumerate(self.estimators):
                oof[te, j] = clone(est).fit(X[tr], y[tr]).predict(X[te])
        mask = ~np.isnan(oof).any(axis=1)
        self.final_estimator_ = clone(self.final_estimator or Ridge(alpha=1.0))
        self.final_estimator_.fit(oof[mask], y[mask])
        self.estimators_ = [clone(est).fit(X, y) for _, est in self.estimators]
        self.n_features_in_ = X.shape[1]
        return self

    def predict(self, X):
        X = np.asarray(X)
        base = np.column_stack([est.predict(X) for est in self.estimators_])
        return self.final_estimator_.predict(base)
