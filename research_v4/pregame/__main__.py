"""One-shot local state publication. No polling, market reads or orders."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter

from .build import build
from .pricing import seal, stamp


def publish(folder, destination, simulation_asof=None):
    """Create a new local slate file. Require a second, independent registration clock upstream."""
    simulation = simulation_asof is not None
    asof = stamp(simulation_asof) if simulation else datetime.now(timezone.utc)
    timings = {}
    results = build(folder,asof,simulation=simulation,timings=timings)
    if not simulation:
        # Advance to the real end of computation. A quote arriving while computing
        # must never count as a first quote after a precomputed state.
        finished = datetime.now(timezone.utc)
        if finished<asof:
            raise ValueError('clock rollback')
        for state in results:
            state['asof'] = finished.isoformat()
            if state['status']=='ready':
                if finished >= stamp(state['tip_utc']):
                    state.update(status='abstain',reason='started during calculation',curve=None,pre_model=None)
                else:
                    state['curve']['asof'] = state['asof']
            seal(state)
    start = perf_counter()
    destination = Path(destination)
    destination.parent.mkdir(parents=True,exist_ok=True)
    with NamedTemporaryFile(mode='w',dir=destination.parent,delete=False) as temp:
        try:
            for state in results:
                temp.write(json.dumps(state,allow_nan=False)+'\n')
            temp.flush()
            os.fsync(temp.fileno())
            os.link(temp.name,destination)  # fail rather than replace earlier evidence
        finally:
            Path(temp.name).unlink(missing_ok=True)
    timings['write_and_sync_ms']=1000*(perf_counter()-start)
    return dict(simulation=simulation,rows=len(results),ready=sum(a['status']=='ready' for a in results),
                timing=timings)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('destination',type=Path)
    parser.add_argument('--simulation-asof')
    opts=parser.parse_args()
    print(json.dumps(publish(opts.folder,opts.destination,opts.simulation_asof),indent=2))
