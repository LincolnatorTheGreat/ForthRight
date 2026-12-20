"""Sharding for the fuzzers and cross-checks.

run_tests.py -j N starts several shards of one suite, with SHARD and SHARDS
in the environment. Each shard runs every SHARDS-th case, and every case is
seeded from its own number, so the shards together run exactly the cases one
unsharded run would, whatever the shard count. Work done once per suite (fixed
programs, the error-code table) runs in shard 0 only."""
import os
SHARD = int(os.environ.get('SHARD', '0'))
SHARDS = int(os.environ.get('SHARDS', '1'))
# With SHARD_EXTRAS=1 the once-per-suite work gets a shard of its own (the
# last), so it doesn't land on top of a share of the random cases.
APART = os.environ.get('SHARD_EXTRAS') == '1' and SHARDS > 1
CASE_SHARDS = SHARDS - 1 if APART else SHARDS
first = SHARD == SHARDS - 1 if APART else SHARD == 0


def mine(t):
    return SHARD < CASE_SHARDS and t % CASE_SHARDS == SHARD


def case_seed(seed, t):
    return seed * 1000003 + t
