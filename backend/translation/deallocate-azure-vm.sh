#!/usr/bin/env bash
set -euo pipefail

resource_id="${AZURE_VM_RESOURCE_ID:-}"
if [[ "$resource_id" != /subscriptions/*/providers/Microsoft.Compute/virtualMachines/* ]]; then
  echo "A valid AZURE_VM_RESOURCE_ID is required." >&2
  exit 2
fi

token_response="$(curl --silent --show-error --fail --connect-timeout 2 --max-time 8 \
  --noproxy '*' -H Metadata:true \
  'http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&resource=https%3A%2F%2Fmanagement.azure.com%2F')"
access_token="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])' <<<"$token_response")"
unset token_response
curl --silent --show-error --fail --retry 3 --request POST \
  --header "Authorization: Bearer ${access_token}" \
  "https://management.azure.com${resource_id}/deallocate?api-version=2024-11-01" >/dev/null
unset access_token
