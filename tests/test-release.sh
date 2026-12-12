#!/usr/bin/env bash
# Exercise the review gate in a temp folder. No cloud client or real state is used.
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
export RUNNER_TEMP="$(mktemp -d)"
mkdir -p "$RUNNER_TEMP"/{scripts,terraform,bin}
cp "$repo/scripts/release.sh" "$RUNNER_TEMP/scripts/"
export GITHUB_STEP_SUMMARY="$RUNNER_TEMP/summary" GITHUB_RUN_ID=42 GITHUB_SHA=example
export TF_VAR_account_id=000000000000 TF_VAR_budget_email=student@example.invalid TF_VAR_budget_usd=10
export STATE_BUCKET=local-fixture AWS_REGION=ap-southeast-2 STAGE=destroy DIGEST='' PLAN_RUN=42
cat > "$RUNNER_TEMP/bin/terraform" <<'MOCK'
#!/usr/bin/env bash
set -eu
echo private-fixture >&2
case "$1" in
  init|state) ;;
  plan) echo private-fixture > "$RUNNER_TEMP/deployment.tfplan" ;;
  show) echo '{"resource_changes":[{"change":{"actions":["delete"]}}]}' ;;
  apply) echo applied >> "$RUNNER_TEMP/applied" ;;
  *) exit 1 ;;
esac
MOCK
cat > "$RUNNER_TEMP/bin/aws" <<'MOCK'
#!/usr/bin/env bash
set -eu
[[ "$1 $2" == "s3 cp" ]]
if [[ "$3" == s3://* ]]; then
  cp "$RUNNER_TEMP/stored" "$4"
else
  cp "$3" "$RUNNER_TEMP/stored"
fi
MOCK
chmod +x "$RUNNER_TEMP"/bin/*
export PATH="$RUNNER_TEMP/bin:$PATH"
[[ "$(command -v terraform)" == "$RUNNER_TEMP/bin/terraform" && "$(command -v aws)" == "$RUNNER_TEMP/bin/aws" ]]
run_release() {
  MODE="$1" bash "$RUNNER_TEMP/scripts/release.sh" >> "$RUNNER_TEMP/public" 2>&1
}
run_release plan
grep -q 'Create 0 update 0 delete 1' "$GITHUB_STEP_SUMMARY"
export PLAN_SHA256
PLAN_SHA256="$(sha256sum "$RUNNER_TEMP/stored" | cut -d' ' -f1)"
grep -q "$PLAN_SHA256" "$GITHUB_STEP_SUMMARY"
if PLAN_SHA256='' run_release apply; then exit 1; fi
if PLAN_RUN='no' run_release apply; then exit 1; fi
[[ ! -e "$RUNNER_TEMP/applied" ]]
run_release apply
echo changed >> "$RUNNER_TEMP/stored"
if run_release apply; then exit 1; fi
[[ "$(wc -l < "$RUNNER_TEMP/applied")" -eq 1 ]]
if grep -q 'private-fixture' "$RUNNER_TEMP/public" "$GITHUB_STEP_SUMMARY"; then exit 1; fi
echo 'PASS release fixture: private logs, review ID, SHA-256 and changed-plan rejection'
