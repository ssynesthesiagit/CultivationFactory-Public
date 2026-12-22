"""Plan the public CI jobs for this snapshot's test files (PUBLIC_TEST_FILES.json): how many Python and Node shards."""
import json
import math
import os
from pathlib import Path

from public_test_shard import costs, load_seconds, requested_files

MAX_SHARDS = 80
SHARD_TARGET_S = 600          # planned cost of one Python shard: sized by file count, one 25-file shard ran past 60 min
MAX_NODE_SHARDS = 4
NODE_FILES_PER_SHARD = 28


def build_plan(files, seconds):
    """Shard counts and job matrices. A side with no file plans no job (the workflow skips it at count 0)."""
    python = [p for p in files if p.endswith('.py')]
    node = len(files) - len(python)
    count = min(MAX_SHARDS, len(python), math.ceil(sum(costs(python, seconds).values()) / SHARD_TARGET_S) or 1)
    node_count = min(MAX_NODE_SHARDS, math.ceil(node / NODE_FILES_PER_SHARD))
    return {'count': count, 'matrix': {'shard': list(range(count))},
            'node_count': node_count, 'node_matrix': {'shard': list(range(node_count))}}


def main():
    plan = build_plan(requested_files(Path(__file__).resolve().parents[1]), load_seconds())
    with open(os.environ['GITHUB_OUTPUT'], 'a') as stream:
        for name, value in plan.items():
            stream.write(f'{name}={json.dumps(value)}\n')


if __name__ == '__main__':
    main()
