#!/usr/bin/env bash
# Build pyarrow 26.0.1 twice from source against the same prebuilt Arrow C++ 26.0.1:
# "before" is the release tag as is, "after" is the tag with this branch's
# numpy_to_arrow.cc. Then run the same benchmark on both, interleaved, on this machine.
#
# Needs: a conda env (CONDA_PREFIX) with libarrow-all=26.0.1, compilers, cmake, ninja,
# cython, numpy, scikit-build-core, setuptools_scm, libcst and matplotlib.
# Usage: run.sh <repo checkout with tags> <output dir>
set -euo pipefail

REPO=$(cd "$1" && pwd)
OUT=$(mkdir -p "$2" && cd "$2" && pwd)
HERE=$(cd "$(dirname "$0")" && pwd)
TAG=apache-arrow-26.0.1
FILE=python/pyarrow/src/arrow/python/numpy_to_arrow.cc
WORK=$OUT/work
ROUNDS=${ROUNDS:-2}
export REPEAT=${REPEAT:-15}
export CMAKE_PREFIX_PATH=$CONDA_PREFIX
export PYARROW_WITH_GANDIVA=0  # libarrow-all ships Gandiva, but pyarrow's Gandiva needs LLVM
export CMAKE_BUILD_PARALLEL_LEVEL=${CMAKE_BUILD_PARALLEL_LEVEL:-$(nproc)}

mkdir -p "$WORK/src/before" "$WORK/src/after" "$WORK/wheels" "$WORK/site"
git -C "$REPO" archive "$TAG" | tar -x -C "$WORK/src/before"
git -C "$REPO" archive "$TAG" | tar -x -C "$WORK/src/after"
git -C "$REPO" show "HEAD:$FILE" > "$WORK/src/after/$FILE"
git -C "$REPO" diff --stat "$TAG" HEAD -- "$FILE" > "$OUT/patch_stat.txt"
git -C "$REPO" diff "$TAG" HEAD -- "$FILE" > "$OUT/patch.diff"

for v in before after; do
  version=26.0.1; [ "$v" = after ] && version=26.0.1+bitmap
  SETUPTOOLS_SCM_PRETEND_VERSION_FOR_PYARROW=$version SETUPTOOLS_SCM_PRETEND_VERSION=$version \
    python -m pip wheel -v --no-build-isolation --no-deps "$WORK/src/$v/python" \
      --config-settings=cmake.build-type=Release \
      -w "$WORK/wheels/$v" > "$OUT/build_$v.log" 2>&1 \
    || { tail -100 "$OUT/build_$v.log"; exit 1; }
  python -m pip install -q --no-deps --target "$WORK/site/$v" "$WORK"/wheels/$v/*.whl
done

for r in $(seq "$ROUNDS"); do
  for v in before after; do
    echo "round $r: $v"
    PYTHONPATH=$WORK/site/$v python "$HERE/bench.py" > "$OUT/${v}_round$r.json"
  done
done

{
  echo "cpu: $(lscpu | sed -n 's/^Model name: *//p' | head -1) ($(nproc) cores, $(uname -m))"
  echo "compiler: $(${CXX:-c++} --version | head -1)"
  echo "arrow c++: $(python - <<<'import sys; sys.path.insert(0, "'"$WORK/site/before"'"); import pyarrow as pa; print(pa.cpp_version)')"
  echo "numpy: $(python -c 'import numpy; print(numpy.__version__)')"
  grep -m1 -o 'CMAKE_CXX_FLAGS:.*' "$OUT/build_after.log" || true
  grep -m1 -o "Build Type:.*" "$OUT/build_after.log" || true
} > "$OUT/env.txt"

python "$HERE/report.py" "$OUT"
