#!/usr/bin/env bash
# Build the image and create or update the helpdesk's AgentCore stack. See README.md here.
#
#   AWS_REGION=us-west-2 deploy/agentcore/deploy.sh
#
# Settings are stack parameters. One left unset here keeps the value of the last deploy,
# or takes the template's default on the first:
#   DRY_RUN, LIVE_USERS, MODEL_PROVIDERS, BEDROCK_MODEL, DATABASE_BACKUP_DAYS
set -euo pipefail
cd "$(dirname "$0")/../.."

for tool in aws docker; do
  command -v "$tool" >/dev/null || { echo "$tool is not installed: deploy/agentcore/README.md, step 1." >&2; exit 1; }
done
docker info >/dev/null 2>&1 || { echo "Docker is not running." >&2; exit 1; }

REGION=${AWS_REGION:?set AWS_REGION}
export AWS_REGION AWS_PAGER=""
STACK=${STACK_NAME:-northwind-helpdesk}
REPO=$STACK
ENV_SECRET=${ENV_SECRET:-$STACK/env}
SIGNING_SECRET=${SIGNING_SECRET:-$STACK/slack-signing-secret}

secret_arn() {
  aws secretsmanager describe-secret --region "$REGION" --secret-id "$1" --query ARN --output text ||
    { echo "Secret $1 is missing. Create it first: deploy/agentcore/README.md, step 4." >&2; return 1; }
}
ENV_ARN=$(secret_arn "$ENV_SECRET")
SIGNING_ARN=$(secret_arn "$SIGNING_SECRET")

ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
REGISTRY=$ACCOUNT.dkr.ecr.$REGION.amazonaws.com
IMAGE=$REGISTRY/$REPO:$(date -u +%Y%m%dT%H%M%SZ)
BUCKET=$STACK-deploy-$ACCOUNT-$REGION

aws ecr describe-repositories --region "$REGION" --repository-names "$REPO" >/dev/null 2>&1 ||
  aws ecr create-repository --region "$REGION" --repository-name "$REPO" \
    --image-tag-mutability IMMUTABLE --image-scanning-configuration scanOnPush=true >/dev/null
aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null || aws s3 mb "s3://$BUCKET" --region "$REGION"

aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY"
docker build --platform linux/arm64 --provenance=false -f deploy/agentcore/Dockerfile -t "$IMAGE" .
docker push "$IMAGE"

# Zones AgentCore supports in every Region it runs in: az1, and az2 (az3 in us-west-1).
zone() {
  aws ec2 describe-availability-zones --region "$REGION" --filters Name=zone-type,Values=availability-zone \
    --query "AvailabilityZones[?ends_with(ZoneId, '-$1')].ZoneName | [0]" --output text
}
ZONE_A=$(zone az1)
ZONE_B=$(zone "$([ "$REGION" = us-west-1 ] && echo az3 || echo az2)")

PACKAGED=$(mktemp)
trap 'rm -f "$PACKAGED" "$PACKAGED.json"' EXIT
aws cloudformation package --region "$REGION" --template-file deploy/agentcore/template.yaml \
  --s3-bucket "$BUCKET" --output-template-file "$PACKAGED" >/dev/null

PARAMS=("ImageUri=$IMAGE" "RepositoryName=$REPO" "HelpdeskSecretArn=$ENV_ARN" "SigningSecretArn=$SIGNING_ARN"
  "ZoneA=$ZONE_A" "ZoneB=$ZONE_B")
[ -z "${DRY_RUN+x}" ] || PARAMS+=("DryRun=$DRY_RUN")
[ -z "${LIVE_USERS+x}" ] || PARAMS+=("LiveUsers=$LIVE_USERS")
[ -z "${MODEL_PROVIDERS+x}" ] || PARAMS+=("ModelProviders=$MODEL_PROVIDERS")
[ -z "${BEDROCK_MODEL+x}" ] || PARAMS+=("BedrockModel=$BEDROCK_MODEL")
[ -z "${DATABASE_BACKUP_DAYS+x}" ] || PARAMS+=("DatabaseBackupDays=$DATABASE_BACKUP_DAYS")

aws cloudformation deploy --region "$REGION" --stack-name "$STACK" --template-file "$PACKAGED" \
  --capabilities CAPABILITY_IAM --parameter-overrides "${PARAMS[@]}"

# Create or update the database, its roles and its tables, from inside the VPC.
MIGRATE=$(aws cloudformation describe-stacks --region "$REGION" --stack-name "$STACK" \
  --query "Stacks[0].Outputs[?OutputKey=='MigrateFunctionName'].OutputValue" --output text)
FAILED=$(aws lambda invoke --region "$REGION" --function-name "$MIGRATE" --cli-read-timeout 180 \
  --query FunctionError --output text "$PACKAGED.json")
cat "$PACKAGED.json"; echo
[ "$FAILED" = None ] || { echo "The database migration failed; see the log of $MIGRATE." >&2; exit 1; }

aws cloudformation describe-stacks --region "$REGION" --stack-name "$STACK" \
  --query "Stacks[0].Outputs[].[OutputKey,OutputValue]" --output table
echo "A session that is already running keeps the old version until it stops: manage.py restart"
