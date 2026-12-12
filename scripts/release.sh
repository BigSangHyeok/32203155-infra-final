#!/usr/bin/env bash
# Runs only when a repository operator dispatches the AWS release workflow.
set -euo pipefail
umask 077
# Keep provider diagnostics, plan values, endpoints and AWS identifiers off public logs.
# Only the explicit summary lines below are published.
exec 3>&2
trap 'echo "Release step failed at line $LINENO. Review privately before retrying." >&3' ERR
exec >"${RUNNER_TEMP:?}/private-release.log" 2>&1
cd "$(dirname "$0")/../terraform"
: "${STATE_BUCKET:?}" "${TF_VAR_account_id:?}" "${TF_VAR_budget_email:?}" "${TF_VAR_budget_usd:?}"
if [[ "$MODE" != image ]]; then
  case "$STAGE" in
    foundation|destroy) [[ -z "$DIGEST" ]] ;;
    migration|service) [[ "$DIGEST" =~ ^sha256:[0-9a-f]{64}$ ]] ;;
    *) exit 1 ;;
  esac
fi
export TF_IN_AUTOMATION=1 TF_VAR_offline_plan=false
printf 'terraform {\n  backend "s3" {}\n}\n' > backend_override.tf
terraform init -input=false -lockfile=readonly -backend-config="bucket=$STATE_BUCKET" \
  -backend-config="key=campus/terraform.tfstate" -backend-config="region=$AWS_REGION" \
  -backend-config="encrypt=true" -backend-config="use_lockfile=true"

if [[ "$MODE" == image ]]; then
  repo=$(terraform output -raw repository_url)
  aws ecr get-login-password | docker login --username AWS --password-stdin "${repo%%/*}"
  digest=$(aws ecr describe-images --repository-name "${repo#*/}" --image-ids "imageTag=$GITHUB_SHA" \
    --query 'imageDetails[0].imageDigest' --output text 2>/dev/null || true)
  if [[ -z "$digest" || "$digest" == None ]]; then
    docker build --platform linux/amd64 -t "$repo:$GITHUB_SHA" ../app
    docker push "$repo:$GITHUB_SHA"
    digest=$(aws ecr describe-images --repository-name "${repo#*/}" --image-ids "imageTag=$GITHUB_SHA" \
      --query 'imageDetails[0].imageDigest' --output text)
  fi
  echo "Image digest: $digest" >> "$GITHUB_STEP_SUMMARY"
  exit 0
fi

export TF_VAR_stage="$STAGE" TF_VAR_image_digest="$DIGEST"
args=()
file="$RUNNER_TEMP/deployment.tfplan"
target="s3://$STATE_BUCKET/campus/review/$GITHUB_SHA/$STAGE/${DIGEST:-none}"
if [[ "$STAGE" == destroy ]]; then
  export TF_VAR_stage=foundation TF_VAR_image_digest=''
  args+=(-destroy)
elif [[ "$STAGE" == migration ]]; then
  # On upgrades keep the existing application running during the migration.
  if terraform state list | grep -Fx 'aws_ecs_service.web[0]' > /dev/null; then
    export TF_VAR_stage=service
    args+=('-target=aws_ecs_task_definition.task["migration"]')
  fi
fi
if [[ "$MODE" == plan ]]; then
  terraform plan -input=false -no-color "${args[@]}" -out="$file"
  if [[ "$STAGE" != destroy ]]; then
    terraform show -json "$file" | python policy/check_plan.py
    # A foundation-only plan must never tear down an existing service.
    terraform show -json "$file" | python -c 'import json,sys; changes=json.load(sys.stdin)["resource_changes"]; sys.exit(any(r["type"]=="aws_ecs_service" and "delete" in r["change"]["actions"] for r in changes))'
  fi
  aws s3 cp "$file" "$target/$GITHUB_RUN_ID.tfplan" --sse AES256 --only-show-errors
  {
    echo "Review the private S3 plan before apply. Run ID: $GITHUB_RUN_ID"
    echo "SHA-256: $(sha256sum "$file" | cut -d' ' -f1)"
    terraform show -json "$file" | python -c 'import collections,json,sys; counts=collections.Counter(a for r in json.load(sys.stdin).get("resource_changes", []) for a in r["change"]["actions"]); print("Create", counts["create"], "update", counts["update"], "delete", counts["delete"])'
  } >> "$GITHUB_STEP_SUMMARY"
  exit 0
fi

[[ "$MODE" == apply && "$PLAN_RUN" =~ ^[0-9]+$ && "$PLAN_SHA256" =~ ^[0-9a-f]{64}$ ]]
aws s3 cp "$target/$PLAN_RUN.tfplan" "$file" --only-show-errors
echo "$PLAN_SHA256  $file" | sha256sum --check --status
if [[ "$STAGE" == service ]]; then
  # This marker exists only after the task for this commit/digest exited zero.
  database=$(terraform output -raw database_resource_id)
  aws s3api head-object --bucket "$STATE_BUCKET" --key "campus/migrations/$database/$GITHUB_SHA/$DIGEST.ok" >/dev/null
fi
terraform apply -input=false -no-color "$file"
if [[ "$STAGE" == migration ]]; then
  terraform output -json migration_request > "$RUNNER_TEMP/request.json"
  result=$(aws ecs run-task --cli-input-json "file://$RUNNER_TEMP/request.json")
  arn=$(jq -er 'select(.failures|length==0) | .tasks[0].taskArn' <<< "$result")
  cluster=$(jq -r '.cluster' "$RUNNER_TEMP/request.json")
  aws ecs wait tasks-stopped --cluster "$cluster" --tasks "$arn"
  aws ecs describe-tasks --cluster "$cluster" --tasks "$arn" | jq -e '.tasks[0].containers[] | select(.name=="migration") | .exitCode==0'
  database=$(terraform output -raw database_resource_id)
  printf 'success\n' | aws s3 cp - "s3://$STATE_BUCKET/campus/migrations/$database/$GITHUB_SHA/$DIGEST.ok" --sse AES256
elif [[ "$STAGE" == service ]]; then
  url=$(terraform output -raw service_url)
  curl --retry 12 --retry-all-errors --retry-delay 5 --fail "$url/ready"
  curl --fail --silent "$url/api/events" | jq -e 'type=="array" and length>0'
elif [[ "$STAGE" == destroy ]]; then
  [[ -z "$(terraform state list)" ]]
fi
