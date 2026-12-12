#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../terraform"
# Keep the offline fixtures away from real state, tfvars and backend overrides.
for dir in . ../bootstrap; do
  for local_file in "$dir"/{backend_override.tf,*.tfstate,*.tfvars,*.tfvars.json,.terraform/terraform.tfstate}; do
    if [[ -f "$local_file" ]]; then
      echo "Use a clean checkout without a configured backend, local state or real inputs." >&2
      exit 1
    fi
  done
done
export TF_IN_AUTOMATION=1 AWS_EC2_METADATA_DISABLED=true TF_VAR_offline_plan=true
# Deliberately invalid credentials. These plans start from empty CI state.
export AWS_ACCESS_KEY_ID=offline-example AWS_SECRET_ACCESS_KEY=offline-example
unset AWS_PROFILE AWS_SESSION_TOKEN
evidence="${RUNNER_TEMP:-$(mktemp -d)}/infra-checks"
mkdir -p "$evidence"
terraform -chdir=../bootstrap fmt -check -recursive
terraform -chdir=../bootstrap init -input=false -lockfile=readonly
terraform -chdir=../bootstrap validate -no-color
tflint --chdir=../bootstrap --format compact --no-color
terraform fmt -check -recursive
terraform init -input=false -lockfile=readonly
terraform validate -no-color | tee "$evidence/validate.txt"
{
  tflint --version
  tflint --format compact --no-color
  echo "PASS: tflint completed with 0 findings."
} | tee "$evidence/tflint.txt"
for stage in foundation migration service; do
  saved="$evidence/$stage.tfplan"
  terraform plan -input=false -refresh=false -no-color -var-file=terraform.tfvars.example \
    -var="stage=$stage" -var="image_digest=sha256:$(printf '%064d' 0)" -out="$saved" > "$saved.txt"
  grep '^Plan:' "$saved.txt" | tee "$evidence/$stage.txt"
  terraform show -json "$saved" | python policy/check_plan.py | tee -a "$evidence/$stage.txt"
  if [[ "$stage" == service ]]; then
    terraform show -json "$saved" | python policy/test_rules.py | tee -a "$evidence/$stage.txt"
    terraform show -json "$saved" | python policy/test_access.py | tee -a "$evidence/$stage.txt"
  fi
done

# PITR uses a fixed example timestamp and an isolated probe in this offline plan.
saved="$evidence/service-recovery.tfplan"
terraform plan -input=false -refresh=false -no-color -var-file=terraform.tfvars.example \
  -var=stage=service -var="image_digest=sha256:$(printf '%064d' 0)" \
  -var='recovery={restore_time="2026-01-02T03:04:05Z",run="b8dca4fe1279",event=9,confirmed=48}' \
  -out="$saved" > "$saved.txt"
terraform show -json "$saved" | python policy/check_plan.py | tee -a "$evidence/service.txt"

terraform show -json "$saved" | python policy/check_recovery.py | tee -a "$evidence/service.txt"

# S2 minimum capacity.
saved="$evidence/service-s2.tfplan"
terraform plan -input=false -refresh=false -no-color -var-file=terraform.tfvars.example \
  -var=stage=service -var=web_min_tasks=3 -var="image_digest=sha256:$(printf '%064d' 0)" \
  -out="$saved" > "$saved.txt"
terraform show -json "$saved" | python policy/check_plan.py | tee -a "$evidence/service.txt"

# S1 is opt-in. Run both capacities against fresh local state in CI only.
for capacity in 2 3; do
  saved="$evidence/service-s1-$capacity.tfplan"
  terraform plan -input=false -refresh=false -no-color -var-file=terraform.tfvars.example \
    -var=stage=service -var=s1_monitoring=true -var="web_min_tasks=$capacity" \
    -var="image_digest=sha256:$(printf '%064d' 0)" -out="$saved" > "$saved.txt"
  terraform show -json "$saved" | python policy/check_plan.py | tee -a "$evidence/service.txt"
done

python ../tests/test_architecture.py --plans "$evidence" | tee -a "$evidence/service.txt"
