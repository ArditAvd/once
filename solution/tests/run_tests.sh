#!/bin/sh
# Runs the once hook tests: realistic hook JSON piped into scripts/once-hook, one scratch git repo per test.
cd "$(dirname "$0")" && exec python3 -s test_once.py "$@"
