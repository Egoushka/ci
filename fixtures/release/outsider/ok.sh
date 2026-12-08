#!/usr/bin/env bash
set -eu
echo "outsider fixture: ok as $(id -un) in $(pwd)"
[ -z "${GH_TOKEN:-}" ] || { echo "token leaked into the outsider environment"; exit 1; }
