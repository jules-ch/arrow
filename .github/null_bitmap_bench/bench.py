# Same benchmark as the Apple M4 figures in the PR (pa.array on 25.9M values).
import json, os, sys, timeit
import numpy as np
import pyarrow as pa

n = 25_920_000
rng = np.random.default_rng(42)

def null_mask(rate):
    if rate == "sparse":  # 10 nulls in the whole array
        m = np.zeros(n, bool); m[rng.choice(n, 10, replace=False)] = True
        return m
    return rng.random(n) < rate

def t(fn):
    return [x * 1e3 for x in timeit.repeat(fn, number=1, repeat=int(os.environ.get("REPEAT", "30")))]

res = {}
for rate in [0, 0.01, 0.05, 0.5, 0.9, 1.0, "sparse"]:
    nul = null_mask(rate)
    v = rng.random(n); v[nul] = np.nan
    d = np.arange(n).astype("datetime64[s]"); d[nul] = np.datetime64("NaT", "s")
    v2 = np.repeat(v, 2)[::2]            # stride 16 bytes
    d2 = np.repeat(d, 2)[::2]
    m2 = np.repeat(nul, 2)[::2]
    clean = rng.random(n)
    for label, fn in {
        "float64 from_pandas": lambda: pa.array(v, from_pandas=True),
        "float64 from_pandas strided": lambda: pa.array(v2, from_pandas=True),
        "datetime64": lambda: pa.array(d),
        "datetime64 strided": lambda: pa.array(d2),
        "float64 mask=": lambda: pa.array(clean, mask=nul),
        "float64 mask= strided": lambda: pa.array(clean, mask=m2),
    }.items():
        assert fn().null_count == nul.sum(), (label, rate)
        res[f"{label}|{rate}"] = t(fn)
json.dump({"version": pa.__version__, "res": res}, sys.stdout)
