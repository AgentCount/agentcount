#!/usr/bin/env bash
# Put an already built and verified commit into use. Called by deploy.yml.
#
#   PROJECT=… REGION=… IMAGES=… ./scripts/release.sh COMMIT
#
# The API is tried first on an address of its own, without visitors. Only if it
# answers do visitors and the weekly jobs move to the new version, so a failure
# here leaves everything as it was.
set -euo pipefail
commit="${1:?usage: release.sh <commit>}"
run=(--project "$PROJECT" --region "$REGION")

live="$(gcloud run services describe agentcount-api "${run[@]}" \
    --format='value(spec.template.spec.containers[0].image)')"
live="${live##*:}"
echo "live API: $live"

# Migrations are applied by a person. Releasing code that expects a table
# nobody has created would break the site.
if [ "${MIGRATED:-false}" != true ]; then
    if ! git cat-file -e "$live^{commit}" 2>/dev/null; then
        echo "STOPPED: cannot tell which commit is live, so cannot tell whether migrations are waiting."
        exit 1
    fi
    waiting="$(git diff --name-only "$live" "$commit" -- migrations/)"
    if [ -n "$waiting" ]; then
        echo "STOPPED: apply these by hand, then run this workflow again with 'migrated':"
        echo "$waiting"
        exit 1
    fi
fi

gcloud run services update agentcount-api "${run[@]}" \
    --image "$IMAGES/api:$commit" --no-traffic --tag candidate --quiet
url="$(gcloud run services describe agentcount-api "${run[@]}" --format=json \
    | python3 -c 'import json,sys; print(next(t["url"] for t in json.load(sys.stdin)["status"]["traffic"] if t.get("tag") == "candidate"))')"
for path in /api/runs /api/seller-runs; do
    curl -fsS -m 60 --retry 3 "$url$path" \
        | python3 -c 'import json,sys; d = json.load(sys.stdin); assert isinstance(d, list) and d, "empty answer"'
    echo "candidate answers $path"
done

gcloud run services update-traffic agentcount-api "${run[@]}" --to-latest --quiet

# The jobs look up `latest` each time they start, so moving it is the release.
# `previous` is the way back.
old="$(gcloud artifacts docker images describe "$IMAGES/sweep:latest" \
    --project "$PROJECT" --format='value(image_summary.digest)')"
new="$(gcloud artifacts docker images describe "$IMAGES/sweep:$commit" \
    --project "$PROJECT" --format='value(image_summary.digest)')"
if [ "$old" != "$new" ]; then
    gcloud artifacts docker tags add "$IMAGES/sweep@$old" "$IMAGES/sweep:previous" --quiet
    gcloud artifacts docker tags add "$IMAGES/sweep@$new" "$IMAGES/sweep:latest" --quiet
fi
echo "released $commit"
