import numpy as np
import pandas as pd

from mts_guardian.detection.features import detect, latency_flag


def _x():
    return pd.DataFrame({
        "requests": [20, 20, 2, 20], "failures": [0, 0, 0, 10],
        "err_med": [0.01] * 4, "p95_ratio": [0.1, 2.0, 3.0, 0.0],
    })


def test_latency_flag_ignores_tiny_cells():
    assert latency_flag(_x(), 1.0, min_req=5).tolist() == [0, 1, 0, 0]


def test_detect_combines_error_and_latency():
    x = _x()
    only_z = detect(x, {"type": "zscore", "threshold": 4})
    both = detect(x, {"type": "zscore", "threshold": 4, "latency": 1.0, "min_req": 5})
    assert only_z.tolist() == [0, 0, 0, 1]
    assert both.tolist() == [0, 1, 0, 1]
    assert isinstance(both, np.ndarray)
