#!/bin/sh
set -eu
umask 077
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
python3 -B -W error -m unittest discover -s research_v5 -t .
for stage in models validation execution evaluate robustness timing desk
do
  python3 -B -W error -m research_v5."${stage}"
done
