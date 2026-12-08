#!/bin/bash
# emu36-iam.sh: week 36 IAM setup. Runs in AWS CloudShell (us-west-2) as the account owner. Safe to run again.
# Makes: policy emu36-role-boundary (the most any app role the agent creates may do), policy emu36-agent-boundary
# (the most user emu-agent may ever do), policy emu36-agent (what it may do: only resources named emu36-*, only
# us-west-2, app roles only with the role boundary on them), and user emu-agent (no console password, no keys yet).
set -euo pipefail
ACCT=$(aws sts get-caller-identity --query Account --output text)
T=$(mktemp -d)
cat > "$T/emu36-role-boundary.json" <<EOF
{"Version":"2012-10-17","Statement":[{"Sid":"WhatAnAppRoleMayEverDo","Effect":"Allow","Action":["s3:*","dynamodb:*","sqs:*","logs:CreateLogGroup","logs:CreateLogStream","logs:PutLogEvents","xray:PutTraceSegments","xray:PutTelemetryRecords"],"Resource":"*"},{"Sid":"NeverAccountWide","Effect":"Deny","Action":["s3:PutAccountPublicAccessBlock"],"Resource":"*"}]}
EOF
cat > "$T/emu36-agent-boundary.json" <<EOF
{"Version":"2012-10-17","Statement":[{"Sid":"TheMostEmuAgentCanEverDo","Effect":"Allow","Action":["cloudformation:*","s3:*","dynamodb:*","sqs:*","lambda:*","apigateway:*","logs:*","cloudwatch:Get*","cloudwatch:List*","cloudwatch:Describe*","cloudtrail:LookupEvents","sts:GetCallerIdentity","iam:CreateRole","iam:PutRolePolicy","iam:DeleteRolePolicy","iam:AttachRolePolicy","iam:DetachRolePolicy","iam:PutRolePermissionsBoundary","iam:GetRole","iam:GetRolePolicy","iam:ListRolePolicies","iam:ListAttachedRolePolicies","iam:ListRoleTags","iam:TagRole","iam:UntagRole","iam:DeleteRole","iam:UpdateRole","iam:UpdateRoleDescription","iam:UpdateAssumeRolePolicy","iam:ListInstanceProfilesForRole","iam:SimulatePrincipalPolicy","iam:PassRole","iam:GetPolicy","iam:GetPolicyVersion","iam:ListPolicyVersions"],"Resource":"*"},{"Sid":"OnlyOregon","Effect":"Deny","NotAction":["iam:*","sts:*","s3:*"],"Resource":"*","Condition":{"StringNotEquals":{"aws:RequestedRegion":"us-west-2"}}},{"Sid":"NeverAccountWide","Effect":"Deny","Action":["s3:PutAccountPublicAccessBlock"],"Resource":"*"}]}
EOF
cat > "$T/emu36-agent.json" <<EOF
{"Version":"2012-10-17","Statement":[{"Sid":"Stacks","Effect":"Allow","Action":"cloudformation:*","Resource":["arn:aws:cloudformation:us-west-2:$ACCT:stack/emu36-*/*","arn:aws:cloudformation:us-west-2:$ACCT:changeSet/*/*","arn:aws:cloudformation:us-west-2:aws:transform/*"]},{"Sid":"StacksRead","Effect":"Allow","Action":["cloudformation:Describe*","cloudformation:List*","cloudformation:Get*","cloudformation:ValidateTemplate","cloudformation:EstimateTemplateCost"],"Resource":"*"},{"Sid":"Buckets","Effect":"Allow","Action":"s3:*","Resource":["arn:aws:s3:::emu36-*","arn:aws:s3:::emu36-*/*"]},{"Sid":"BucketsList","Effect":"Allow","Action":["s3:ListAllMyBuckets","s3:GetAccountPublicAccessBlock"],"Resource":"*"},{"Sid":"Tables","Effect":"Allow","Action":"dynamodb:*","Resource":["arn:aws:dynamodb:us-west-2:$ACCT:table/emu36-*","arn:aws:dynamodb:us-west-2:$ACCT:table/emu36-*/*"]},{"Sid":"TablesList","Effect":"Allow","Action":["dynamodb:ListTables","dynamodb:DescribeLimits","dynamodb:DescribeEndpoints"],"Resource":"*"},{"Sid":"Queues","Effect":"Allow","Action":"sqs:*","Resource":"arn:aws:sqs:us-west-2:$ACCT:emu36-*"},{"Sid":"QueuesList","Effect":"Allow","Action":"sqs:ListQueues","Resource":"*"},{"Sid":"Functions","Effect":"Allow","Action":"lambda:*","Resource":["arn:aws:lambda:us-west-2:$ACCT:function:emu36-*","arn:aws:lambda:us-west-2:$ACCT:function:emu36-*:*"]},{"Sid":"FunctionsMisc","Effect":"Allow","Action":["lambda:ListFunctions","lambda:GetAccountSettings","lambda:CreateEventSourceMapping","lambda:GetEventSourceMapping","lambda:UpdateEventSourceMapping","lambda:DeleteEventSourceMapping","lambda:ListEventSourceMappings","lambda:TagResource","lambda:UntagResource","lambda:ListTags"],"Resource":"*"},{"Sid":"Apis","Effect":"Allow","Action":"apigateway:*","Resource":"arn:aws:apigateway:us-west-2::/*"},{"Sid":"Logs","Effect":"Allow","Action":"logs:*","Resource":["arn:aws:logs:us-west-2:$ACCT:log-group:/aws/lambda/emu36-*","arn:aws:logs:us-west-2:$ACCT:log-group:/aws/lambda/emu36-*:*","arn:aws:logs:us-west-2:$ACCT:log-group:/aws/apigateway/emu36-*","arn:aws:logs:us-west-2:$ACCT:log-group:/aws/apigateway/emu36-*:*"]},{"Sid":"LogsRead","Effect":"Allow","Action":["logs:DescribeLogGroups","logs:StartQuery","logs:GetQueryResults","logs:StopQuery","logs:DescribeQueries"],"Resource":"*"},{"Sid":"Metrics","Effect":"Allow","Action":["cloudwatch:GetMetricData","cloudwatch:GetMetricStatistics","cloudwatch:ListMetrics","cloudwatch:DescribeAlarms"],"Resource":"*"},{"Sid":"AppRolesOnlyWithTheBoundary","Effect":"Allow","Action":["iam:CreateRole","iam:PutRolePolicy","iam:DeleteRolePolicy","iam:AttachRolePolicy","iam:DetachRolePolicy","iam:PutRolePermissionsBoundary"],"Resource":"arn:aws:iam::$ACCT:role/emu36-*","Condition":{"StringEquals":{"iam:PermissionsBoundary":"arn:aws:iam::$ACCT:policy/emu36-role-boundary"}}},{"Sid":"AppRoles","Effect":"Allow","Action":["iam:GetRole","iam:GetRolePolicy","iam:ListRolePolicies","iam:ListAttachedRolePolicies","iam:ListRoleTags","iam:TagRole","iam:UntagRole","iam:DeleteRole","iam:UpdateRole","iam:UpdateRoleDescription","iam:UpdateAssumeRolePolicy","iam:ListInstanceProfilesForRole","iam:SimulatePrincipalPolicy"],"Resource":"arn:aws:iam::$ACCT:role/emu36-*"},{"Sid":"PassAppRoles","Effect":"Allow","Action":"iam:PassRole","Resource":"arn:aws:iam::$ACCT:role/emu36-*","Condition":{"StringEquals":{"iam:PassedToService":["lambda.amazonaws.com","apigateway.amazonaws.com"]}}},{"Sid":"PoliciesRead","Effect":"Allow","Action":["iam:GetPolicy","iam:GetPolicyVersion","iam:ListPolicyVersions"],"Resource":"*"},{"Sid":"Trail","Effect":"Allow","Action":"cloudtrail:LookupEvents","Resource":"*"}]}
EOF
upsert() {
  local name=$1 arn="arn:aws:iam::$ACCT:policy/$1"
  if aws iam get-policy --policy-arn "$arn" >/dev/null 2>&1; then
    for v in $(aws iam list-policy-versions --policy-arn "$arn" --query 'Versions[?IsDefaultVersion==`false`].VersionId' --output text); do
      aws iam delete-policy-version --policy-arn "$arn" --version-id "$v"
    done
    aws iam create-policy-version --policy-arn "$arn" --policy-document "file://$T/$name.json" --set-as-default >/dev/null
    echo "updated policy $name"
  else
    aws iam create-policy --policy-name "$name" --policy-document "file://$T/$name.json" \
      --tags Key=Project,Value=coderlog-w36 >/dev/null
    echo "created policy $name"
  fi
}
upsert emu36-role-boundary
upsert emu36-agent-boundary
upsert emu36-agent
if aws iam get-user --user-name emu-agent >/dev/null 2>&1; then
  echo "user emu-agent already there"
else
  aws iam create-user --user-name emu-agent --tags Key=Project,Value=coderlog-w36 >/dev/null
  echo "created user emu-agent"
fi
aws iam put-user-permissions-boundary --user-name emu-agent \
  --permissions-boundary "arn:aws:iam::$ACCT:policy/emu36-agent-boundary"
aws iam attach-user-policy --user-name emu-agent --policy-arn "arn:aws:iam::$ACCT:policy/emu36-agent"
echo "--- emu-agent now:"
aws iam get-user --user-name emu-agent --query 'User.PermissionsBoundary.PermissionsBoundaryArn' --output text | sed "s/$ACCT/<account>/g"
aws iam list-attached-user-policies --user-name emu-agent --query 'AttachedPolicies[].PolicyName' --output text
aws iam list-access-keys --user-name emu-agent --query 'length(AccessKeyMetadata)' --output text | sed 's/^/access keys: /'
rm -rf "$T"
echo "EMU36 IAM DONE"
