"""Sharding for the fuzzers and cross-checks.

run_tests.py -j N starts several shards of one suite, with SHARD and SHARDS
in the environment. Each shard runs every SHARDS-th case, and every case is
seeded from its own number, so the shards together run exactly the cases one
unsharded run would, whatever the shard count. Work done once per suite (fixed
programs, the error-code table) runs in shard 0 only."""
import os
SHARD = int(os.environ.get('SHARD', '0'))
SHARDS = int(os.environ.get('SHARDS', '1'))
first = SHARD == 0


def mine(t):
    return t % SHARDS == SHARD


def case_seed(seed, t):
    return seed * 1000003 + t
