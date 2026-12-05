"""Chứng minh model đang deploy là Random Forest + Ensemble: mở artifacts/model.joblib và in cấu trúc."""
import joblib

pipe = joblib.load("artifacts/model.joblib")
print("Pipeline:", [name for name, _ in pipe.steps])
ens = pipe.named_steps["model"]
print("Model cuối:", type(ens).__name__, "(ensemble learning — trung bình có trọng số)")
for (name, _), w in zip(ens.estimators, ens.weights):
    est = ens.named_estimators_[name]
    line = f"  - {name:6} {type(est).__name__:32} trọng số {w}"
    if hasattr(est, "estimators_") and isinstance(est.estimators_, list):
        t = est.estimators_[0].tree_
        line += f" | {len(est.estimators_)} cây, depth thật {max(e.tree_.max_depth for e in est.estimators_)}, cây #0 có {t.node_count} node"
    else:
        line += f" | {est.n_iter_} vòng boosting"
    print(line)
