"""Read-only exact-state table benchmark; never runs a model client."""
import argparse
import cProfile
import json
import os
from pathlib import Path
import sys
import time
from collections import Counter
import math
import statistics

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ['CF_EMBED_MENU'] = '0'
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from combat.table_text_pool import pack


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', required=True, type=Path)
    parser.add_argument('--match-id', required=True)
    parser.add_argument('--actor-id', default='')
    parser.add_argument('--profile', type=Path)
    parser.add_argument('--warm-profile', type=Path)
    parser.add_argument('--expanded', action='store_true', help='Benchmark the legacy expanded menu')
    parser.add_argument('--eager', action='store_true', help='Benchmark the prior compact menu without lazy actions')
    parser.add_argument('--samples', type=int, default=1)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error('--samples must be positive')
    root = Path(__file__).resolve().parents[1]
    timings = {'uncached': [], 'cached': []}
    for sample, label in ((sample, label) for sample in range(args.samples) for label in ('uncached', 'cached')):
        if label == 'uncached':
            table = TabletopService(CombatService(root, args.data_dir), args.data_dir)
        profile_path = (args.profile if label == 'uncached' else args.warm_profile) if sample == 0 else None
        profiler = cProfile.Profile() if profile_path else None
        start = time.perf_counter()
        if profiler:
            profiler.enable()
        state = table.state(args.match_id, fog=True, fog_view='own',
                            fog_actor_ids=(args.actor_id,) if args.actor_id else (),
                            **({} if args.expanded else {'compact_moves': True, 'lazy': not args.eager}))
        if not args.expanded:
            state = pack(state)
        body = json.dumps(state, separators=(',', ':')).encode()
        elapsed_ms = round((time.perf_counter()-start)*1000, 2)
        if profiler is None:
            timings[label].append(elapsed_ms)
        if profiler:
            profiler.disable()
            profiler.dump_stats(str(profile_path))
        details = Counter()
        for actor in state.get('presentation', {}).get('actors', []):
            for key, value in actor.items():
                details['actor.' + key] += len(json.dumps(value, separators=(',', ':')).encode())
        for group in (state.get('menu') or {}).get('actions', []):
            for key, value in group.items():
                details['action.' + key] += len(json.dumps(value, separators=(',', ':')).encode())
        menu = state.get('menu') or {}
        grid = menu.get('movement_grid') or {}
        move_count = (sum(len(layer[-1]) // 2 for layer in grid['layers'])
                      if isinstance(grid, dict) and grid.get('format') in {'layers-v1', 'layers-v2'}
                      else len(menu.get('moves') or []))
        print(json.dumps({'run': label, 'sample': sample, 'profiled': profiler is not None, 'ms': elapsed_ms,
                          'bytes': len(body),
                          'movement_quotes': move_count, 'action_groups': len(menu.get('actions') or []),
                          'largest_details': details.most_common(8),
                          'sections': {k: len(json.dumps(v, separators=(',', ':')).encode())
                                       for k, v in state.items() if len(json.dumps(v)) > 10000}}), flush=True)
    for label, samples in timings.items():
        if samples:
            print(json.dumps({'run': label, 'samples': len(samples), 'p50_ms': statistics.median(samples),
                              'p95_ms': sorted(samples)[math.ceil(.95 * len(samples)) - 1]}), flush=True)


if __name__ == '__main__':
    main()
