#!/usr/bin/env bash
# Runs INSIDE a freshly built sweep image, before anything may use it.
#
#   docker run --rm --entrypoint /opt/agentcount/scripts/verify-image.sh IMAGE COMMIT
#
# It checks that the image was built from COMMIT and that every program the
# jobs call can start. It judges by exit status (127 not found, 126 cannot
# execute), never by message text: matching text once failed a healthy image.
set -uo pipefail
commit="${1:?usage: verify-image.sh <commit>}"

stamp="$(sweeper --version)"
echo "image reports: $stamp"
case "$stamp" in
    *"checker_commit=$commit") echo "stamp verified" ;;
    *) echo "FATAL: expected checker_commit=$commit"; exit 1 ;;
esac

for b in liveness delta findings export-run heartbeat payments \
         seller-crawl seller-probe seller-settle seller-delta seller-heartbeat; do
    env -u DATABASE_URL "$b" >/dev/null 2>&1
    rc=$?
    case "$rc" in
        126|127) echo "FATAL: $b cannot run (exit $rc)"; exit 1 ;;
        *) echo "  $b runs (exit $rc)" ;;
    esac
done

for t in bash gcloud psql python3 shasum zstd weekly-sweep seller-sweep; do
    command -v "$t" >/dev/null || { echo "FATAL: $t is not in the image"; exit 1; }
done
echo "image verified"
