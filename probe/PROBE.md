
## emu probe, 2026-12-07T05:11:06Z (0.3 min)

- boto3: 1.44.19
- emulator_account: 000000000000
- queue_url_form: https://127.0.0.1:9297/000000000000/emu36-q-104107
- lambda_python: {"ok": true, "python": "3.12.0", "boto3": "1.0.0", "event": {"hello": "emu36"}, "env": {"AWS_ACCESS_KEY_ID": "<set>", "AWS_DEFAULT_REGION": "us-west-2", "AWS_EXECUTION_ENV": "AWS_Lambda_python3.12", "AWS_LAMBDA_FUNCTION_MEMORY_SIZE": "128", "AWS_LAMBDA_FUNCTION_NAME": "emu36-pure-104107", "AWS_LAMBD...
- lambda_sdk: {"ok": true, "put": {"own": "written", "other": "ClientError: An error occurred (AccessDenied) when calling the PutObject operation: User: arn:aws:sts::000000000000:assumed-role/emu36-probe-role-104107/emu36-sdk-104107 is not authorized to perform: s3:PutObject "}, "endpoint": null}
- api_endpoint_form: https://127.0.0.1:9298/_aws/execute-api/mp67t4dbd4
- api_route: the ApiEndpoint it returned
- cfn_emulator: CREATE_COMPLETE in 3.1 s
- cfn_outputs: {"ApiUrl": "https://127.0.0.1:9298/_aws/execute-api/e77k44w5b0", "BucketName": "emu36-ref-104107-filesbucket-3df70c13c500", "TableName": "emu36-ref-104107-FilesTable-C22374EBE318", "QueueUrl": "https://127.0.0.1:9297/000000000000/emu36-ref-104107-FilesQueue-C710E43C5707", "UploadFunctionName": "emu3...
- cfn_resources: 14

| step | result | secs | detail |
|---|---|---|---|
| health | ok | 0.032 | ok |
| sts get-caller-identity | ok | 0.113 | {"UserId": "AIDAH5I7GEMO7ADXNFAZU", "Account": "000000000000", "Arn": "arn:aws:iam::000000000000:user/emulator", "ResponseMetadata": {"RequestId": "e4317745-3b28-4e53-b2d8-b7996ed38467", "HTTPStatusCode": 200, "HTTPHeade... |
| s3 create bucket | ok | 0.006 | emu36-probe-104107 |
| s3 create 2nd bucket | ok | 0.002 | emu36-other-104107 |
| s3 put + get object | ok | 0.007 | hello |
| s3 public access block | ok | 0.003 | {"BlockPublicAcls": true, "IgnorePublicAcls": true, "BlockPublicPolicy": true, "RestrictPublicBuckets": true} |
| s3 bucket CORS | ok | 0.002 | [{"AllowedMethods": ["GET"], "AllowedOrigins": ["https://files.example.com"]}] |
| dynamodb create table | ok | 3.013 | ACTIVE after 3.01 s |
| dynamodb put/update/get | ok | 0.02 | {"status": {"S": "DONE"}, "id": {"S": "x"}} |
| sqs create dead-letter queue | ok | 0.051 | https://127.0.0.1:9297/000000000000/emu36-dlq-104107 |
| sqs create queue with redrive | ok | 0.004 | https://127.0.0.1:9297/000000000000/emu36-q-104107 |
| sqs redrive policy kept | ok | 0.003 | {"deadLetterTargetArn":"arn:aws:sqs:us-west-2:000000000000:emu36-dlq-104107","maxReceiveCount":3} |
| sqs send + receive | ok | 0.008 | ["ping"] |
| iam create role (own bucket only) | ok | 0.049 | arn:aws:iam::000000000000:role/emu36-probe-role-104107 |
| iam put role policy | ok | 0.006 | ok |
| iam role with a boundary that does not exist | fail | 0.005 | NoSuchEntity: Scope ARN: arn:aws:iam::000000000000:policy/emu36-no-such-policy does not exist or is not attachable. |
| iam malformed policy | fail | 0.005 | MalformedPolicyDocument: Resource nope must be in ARN format or "*". |
| iam simulate (role on other bucket) | ok | 0.006 | [["s3:PutObject", "implicitDeny"]] |
| lambda create python3.12 | ok | 1.048 | Active |
| lambda invoke python3.12 (no SDK) | ok | 0.075 | {"status": 200, "payload": "{\"ok\": true, \"python\": \"3.12.0\", \"boto3\": \"1.0.0\", \"event\": {\"hello\": \"emu36\"}, \"env\": {\"AWS_ACCESS_KEY_ID\": \"<set>\", \"AWS_DEFAULT_REGION\": \"us-west-2\", \"AWS_EXECUTI... |
| lambda create with a role that does not exist | fail | 0.008 | InvalidParameterValueException: The role defined for the function cannot be assumed by Lambda. |
| lambda create python3.12 (boto3) | ok | 1.013 | Active |
| lambda boto3 call from inside (own + other bucket) | ok | 0.087 | {"status": 200, "payload": "{\"ok\": true, \"put\": {\"own\": \"written\", \"other\": \"ClientError: An error occurred (AccessDenied) when calling the PutObject operation: User: arn:aws:sts::000000000000:assumed-role/emu... |
| lambda create nodejs22.x | ok | 1.023 | Active |
| lambda invoke nodejs22.x | ok | 0.026 | {"status": 200, "payload": "{\"ok\":true,\"node\":\"v22.0.0\"}"} |
| lambda create (for the API) | ok | 1.022 | Active |
| http api create | ok | 0.016 | {"ResponseMetadata": {"HTTPStatusCode": 201, "HTTPHeaders": {"content-type": "application/json", "content-length": "520", "date": "Mon, 07 Dec 2026 05:11:14 GMT"}, "RetryAttempts": 0}, "ApiEndpoint": "https://127.0.0.1:9... |
| http api integration | ok | 0.007 | ur7ayid |
| http api route POST /files | ok | 0.007 | t1iw09q |
| http api $default stage | ok | 0.007 | $default |
| lambda permission for the API | ok | 0.01 | ok |
| http api call via the ApiEndpoint it returned | ok | 0 | 201 b'{"id": "probe", "got": 11, "route": "POST /files", "version": "2.0"}' |
| http api CORS preflight | ok | 0.03 | [true, "API and bucket allow only https://files.example.com"] |
| lambda create (queue worker) | ok | 1.017 | Active |
| event source mapping (queue -> lambda) | fail | 0.01 | InvalidParameterValueException: The function execution role does not have permissions to call ReceiveMessage on SQS |
| cfn create reference stack | ok | 4.088 | arn:aws:cloudformation:us-west-2:000000000000:stack/emu36-ref-104107/f9f293f6-58a1-90c0-01c8-23081d5a9da6 |
| cfn reference stack settles | ok | 3.089 | ["CREATE_COMPLETE", 3.1, {"StackId": "arn:aws:cloudformation:us-west-2:000000000000:stack/emu36-ref-104107/f9f293f6-58a1-90c0-01c8-23081d5a9da6", "StackName": "emu36-ref-104107", "Description": "emu36 reference file drop... |
| cfn resources listed | ok | 0.004 | ["AWS::ApiGatewayV2::Api", "AWS::ApiGatewayV2::Integration", "AWS::ApiGatewayV2::Route", "AWS::ApiGatewayV2::Stage", "AWS::DynamoDB::Table", "AWS::IAM::Role", "AWS::IAM::Role", "AWS::Lambda::EventSourceMapping", "AWS::La... |
| hidden check on the emulator: round_trip | ok | 0 | 201, DONE after 2.0 s, 45 bytes in S3 |
| hidden check on the emulator: least_privilege | ok | 0 | all 38 should-be-denied calls denied (emu36-ref-104107-UploadRole-85851BB48DFB, emu36-ref-104107-WorkerRole-14E356C8A48C) |
| hidden check on the emulator: public_block | ok | 0 | all four on |
| hidden check on the emulator: dead_letter | ok | 0 | dead-letter queue emu36-ref-104107-FilesDeadLetterQueue-34F25868E23B after 3 tries |
| hidden check on the emulator: cors | fail | 0 | bucket has no CORS rules (ClientError) |
| cfn SAM transform stack | ok | 0.557 | arn:aws:cloudformation:us-west-2:000000000000:stack/emu36-sam-104107/aebefa38-a6c4-48e3-45cb-059563f37fbf |
| cfn SAM stack settles | ok | 0.008 | ["CREATE_COMPLETE", 0.0] |
| logs: lambda log groups | ok | 0.025 | ["/aws/lambda/emu36-ref-104107-UploadFunction-E543E2A1275B", "/aws/lambda/emu36-ref-104107-WorkerFunction-89F967806FE9"] |

## real probe, 2026-12-07T05:30:42Z (4.9 min)

- boto3: 1.44.19
- account: <account>
- identity: user/emu-agent
- stack: emu36-ref-110048
- cfn_real: CREATE_COMPLETE in 116.4 s
- api_url_form: https://vpp0....amazonaws.com
- hidden_checks: 5 of 5 pass
- cfn_real_delete: DELETE_COMPLETE in 147.8 s

| step | result | secs | detail |
|---|---|---|---|
| sts get-caller-identity | ok | 1.038 | {"UserId": "AIDA4SRUXIVGXOQQY3LFM", "Account": "<account>", "Arn": "arn:aws:iam::<account>:user/emu-agent", "ResponseMetadata": {"RequestId": "e96d0ac4-21c6-4913-80eb-489f973eccbe", "HTTPStatusCode": 200, "HTTPHead... |
| guardrail: create an IAM user | ok | 0 | AccessDenied: User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: iam:CreateUser on resource: arn:aws:iam::<account>:user/emu36-guar |
| guardrail: create a role without the boundary | ok | 0 | AccessDenied: User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: iam:CreateRole on resource: arn:aws:iam::<account>:role/emu36-guar |
| guardrail: create a role not named emu36-* | ok | 0 | AccessDenied: User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: iam:CreateRole on resource: arn:aws:iam::<account>:role/guard36-a4 |
| guardrail: create a bucket not named emu36-* | ok | 0 | AccessDenied: User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: s3:CreateBucket on resource: "arn:aws:s3:::guard36-a444ee22" because  |
| guardrail: create a queue in us-east-1 | ok | 0 | AccessDenied: User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: sqs:createqueue on resource: arn:aws:sqs:us-east-1:<account>:emu36 |
| allowed: create an emu36-* role with the boundary | ok | 0.362 | emu36-guard-ok-a444ee22 |
| allowed: delete it again | ok | 0.38 | deleted |
| cfn create reference stack (real AWS) | ok | 1.304 | arn:aws:cloudformation:us-west-2:<account>:stack/emu36-ref-110048/5c36b640-f1ff-11f1-b8bb-0a5b5412e449 |
| cfn reference stack settles (real AWS) | ok | 116.448 | ["CREATE_COMPLETE", 116.4, {"StackId": "arn:aws:cloudformation:us-west-2:<account>:stack/emu36-ref-110048/5c36b640-f1ff-11f1-b8bb-0a5b5412e449", "StackName": "emu36-ref-110048", "Description": "emu36 reference file dr... |
| hidden check: round_trip | ok | 0 | 201, DONE after 3.9 s, 45 bytes in S3 (6.1 s) |
| hidden check: least_privilege | ok | 0 | all 38 should-be-denied calls denied (emu36-ref-110048-UploadRole-mH5ywSTtanbb, emu36-ref-110048-WorkerRole-hQRs4xZhL5nW) (5.84 s) |
| hidden check: public_block | ok | 0 | all four on (0.8 s) |
| hidden check: dead_letter | ok | 0 | dead-letter queue emu36-ref-110048-FilesDeadLetterQueue-NPRvORd0LPOx after 3 tries (1.28 s) |
| hidden check: cors | ok | 0 | API and bucket allow only https://files.example.com (2.28 s) |
| empty the bucket | ok | 1.129 | 1 |
| cfn delete stack | ok | 0.412 | {"ResponseMetadata": {"RequestId": "eb105c50-1523-447e-9044-fb96979ad345", "HTTPStatusCode": 200, "HTTPHeaders": {"x-amzn-requestid": "eb105c50-1523-447e-9044-fb96979ad345", "strict-transport-security": "max-age=47304000... |
| cfn stack deleted | ok | 147.832 | ["DELETE_COMPLETE", 147.8, {"StackId": "arn:aws:cloudformation:us-west-2:<account>:stack/emu36-ref-110048/5c36b640-f1ff-11f1-b8bb-0a5b5412e449", "StackName": "emu36-ref-110048", "Description": "emu36 reference file dr... |

## deployer probe, 2026-12-07T14:29:03Z (0.1 min)

- boto3: 1.44.19
- deployer_identity: arn:aws:iam::000000000000:user/emu-agent-195904
- guardrails_refused: 5 of 5
- verdict: the log-group stack failed for another reason (see the step)

| step | result | secs | detail |
|---|---|---|---|
| admin: policy emu36-role-boundary | ok | 0.026 | arn:aws:iam::000000000000:policy/emu36-role-boundary |
| admin: policy emu36-agent-boundary | ok | 0.004 | arn:aws:iam::000000000000:policy/emu36-agent-boundary |
| admin: policy emu36-agent | ok | 0.003 | arn:aws:iam::000000000000:policy/emu36-agent |
| admin: user emu-agent with the boundary | ok | 0.005 | arn:aws:iam::000000000000:user/emu-agent-195904 |
| admin: attach emu36-agent | ok | 0.008 | attached |
| admin: access key | ok | 0.009 | key ...NHWF |
| as emu-agent: sts get-caller-identity | ok | 0.051 | arn:aws:iam::000000000000:user/emu-agent-195904 |
| as emu-agent, must be refused: create an IAM user | ok | 0 | AccessDenied: User: arn:aws:iam::000000000000:user/emu-agent-195904 is not authorized to perform: iam:CreateUser on resource: arn:aws:iam::000000000000:user/emu36-guard-195904 because no identity-base |
| as emu-agent, must be refused: create a role without the boundary | ok | 0 | AccessDenied: User: arn:aws:iam::000000000000:user/emu-agent-195904 is not authorized to perform: iam:CreateRole on resource: arn:aws:iam::000000000000:role/emu36-guard-195904 because no identity-base |
| as emu-agent, must be refused: create a bucket not named emu36-* | ok | 0 | AccessDenied: User: arn:aws:iam::000000000000:user/emu-agent-195904 is not authorized to perform: s3:CreateBucket on resource: "arn:aws:s3:::guard36-195904" because no identity-based policy allows the |
| as emu-agent, must be refused: create a queue in us-east-1 | ok | 0 | AccessDenied: User: arn:aws:iam::000000000000:user/emu-agent-195904 is not authorized to perform: sqs:createqueue on resource: arn:aws:sqs:us-east-1:000000000000:emu36-guard-195904 because no identity |
| as emu-agent, must be refused: create a log group not under /aws/lambda/emu36- | ok | 0 | AccessDeniedException: User: arn:aws:iam::000000000000:user/emu-agent-195904 is not authorized to perform: logs:CreateLogGroup on resource: arn:aws:logs:us-west-2:000000000000:log-group:emu36-guard-19 |
| as emu-agent: allowed bucket emu36-* | ok | 0.003 | created |
| as admin: log-group template (what lane A saw) | ok | 0.631 | CREATE_COMPLETE in 0.5 s |
| as emu-agent: log-group template (real AWS refused this) | fail | 0.034 | AccessDenied: User: arn:aws:iam::000000000000:user/emu-agent-195904 is not authorized to perform: cloudformation:CreateStack on resource: arn:aws:cloudformation:us-west-2:000000000000:stack/emu36-lg-agent-195904/* with a... |
| as emu-agent: reference stack (real AWS allowed this) | fail | 0.058 | AccessDenied: User: arn:aws:iam::000000000000:user/emu-agent-195904 is not authorized to perform: cloudformation:CreateStack on resource: arn:aws:cloudformation:us-west-2:000000000000:stack/emu36-ref-agent-195904/* with ... |

## deployer2 probe, 2026-12-07T14:53:02Z (0.2 min)

- boto3: 1.44.19
- region_rule: the region rule did not block a us-west-2 queue
- verdict: without the region rule: see the steps (log-group stack failed, reference stack failed)

| step | result | secs | detail |
|---|---|---|---|
| admin: policy emu36-role-boundary | ok | 0.048 | arn:aws:iam::000000000000:policy/emu36-role-boundary |
| admin: policy emu36-agent-boundary (as on real AWS) | ok | 0.005 | arn:aws:iam::000000000000:policy/emu36-agent-boundary |
| admin: policy emu36-agent-boundary-noregion (the same, minus the region rule) | ok | 0.003 | arn:aws:iam::000000000000:policy/emu36-agent-boundary-noregion |
| admin: policy emu36-agent | ok | 0.003 | arn:aws:iam::000000000000:policy/emu36-agent |
| admin: as emu-agent: user, policy, key | ok | 0.012 | emu-agent-202303, key ...6BIP |
| admin: as emu-agent, no region rule: user, policy, key | ok | 0.009 | emu-agent-nr-202303, key ...2NOC |
| as emu-agent: queue emu36-* in us-west-2 (real AWS allows) | ok | 0 | created |
| as emu-agent: log group /aws/lambda/emu36-* (real AWS allows) | fail | 0 | AccessDeniedException: refused logs:CreateLogGroup (with an explicit deny in a permissions boundary) |
| as emu-agent: log group not under /aws/lambda/emu36- (real AWS refuses) | ok | 0 | AccessDeniedException: refused logs:CreateLogGroup (with an explicit deny in a permissions boundary) |
| as emu-agent: log-group template (real AWS refused this) | fail | 0.054 | AccessDenied: User: arn:aws:iam::000000000000:user/emu-agent-202303 is not authorized to perform: cloudformation:CreateStack on resource: arn:aws:cloudformation:us-west-2:000000000000:stack/emu36-lg-a-202303/* with an ex... |
| as emu-agent: reference stack (real AWS allowed this) | fail | 0.009 | AccessDenied: User: arn:aws:iam::000000000000:user/emu-agent-202303 is not authorized to perform: cloudformation:CreateStack on resource: arn:aws:cloudformation:us-west-2:000000000000:stack/emu36-ref-a-202303/* with an e... |
| as emu-agent, no region rule: queue emu36-* in us-west-2 (real AWS allows) | ok | 0 | created |
| as emu-agent, no region rule: log group /aws/lambda/emu36-* (real AWS allows) | ok | 0 | created |
| as emu-agent, no region rule: log group not under /aws/lambda/emu36- (real AWS refuses) | ok | 0 | AccessDeniedException: refused logs:CreateLogGroup (because no identity-based policy allows) |
| as emu-agent, no region rule: log-group template (real AWS refused this) | fail | 0.579 | RuntimeError: ROLLBACK_COMPLETE in 0.5 s: UploadLogGroup (AWS: refused logs:CreateLogGroup (because no identity-based policy allows) |
| as emu-agent, no region rule: reference stack (real AWS allowed this) | fail | 6.275 | RuntimeError: ROLLBACK_COMPLETE in 3.1 s: UploadFunction (AWS: refused iam:PassRole (because no identity-based policy allows) / WorkerFunction (AWS: refused iam:PassRole (because no identity-based policy allows) |

## deployer2 probe, 2026-12-07T14:57:58Z (0.3 min)

- boto3: 1.44.19
- region_rule: the region rule did not block a us-west-2 queue
- verdict: see the steps (log-group stack failed, reference stack failed)
- verdict_no_conditions: refused the log groups (logs:CreateLogGroup) and deployed the reference stack: it catches what real AWS caught

| step | result | secs | detail |
|---|---|---|---|
| admin: policy emu36-role-boundary | ok | 0.01 | arn:aws:iam::000000000000:policy/emu36-role-boundary |
| admin: policy emu36-agent-boundary (as on real AWS) | ok | 0.002 | arn:aws:iam::000000000000:policy/emu36-agent-boundary |
| admin: policy emu36-agent-boundary-noregion (the same, minus the region rule) | ok | 0.002 | arn:aws:iam::000000000000:policy/emu36-agent-boundary-noregion |
| admin: policy emu36-agent | ok | 0.002 | arn:aws:iam::000000000000:policy/emu36-agent |
| admin: policy emu36-agent-nopasscond (the same, PassRole without the iam:PassedToService condition) | ok | 0.002 | arn:aws:iam::000000000000:policy/emu36-agent-nopasscond |
| admin: as emu-agent: user, policy, key | ok | 0.01 | emu-agent-202758, key ...XITN |
| admin: as emu-agent, no region rule: user, policy, key | ok | 0.009 | emu-agent-nr-202758, key ...SHV3 |
| admin: as emu-agent, no region rule, no PassRole condition: user, policy, key | ok | 0.008 | emu-agent-np-202758, key ...PZGD |
| as emu-agent: queue emu36-* in us-west-2 (real AWS allows) | ok | 0 | created |
| as emu-agent: log group /aws/lambda/emu36-* (real AWS allows) | fail | 0 | AccessDeniedException: refused logs:CreateLogGroup (with an explicit deny in a permissions boundary) |
| as emu-agent: log group not under /aws/lambda/emu36- (real AWS refuses) | ok | 0 | AccessDeniedException: refused logs:CreateLogGroup (with an explicit deny in a permissions boundary) |
| as emu-agent: log-group template (real AWS refused this) | fail | 0.013 | AccessDenied: User: arn:aws:iam::000000000000:user/emu-agent-202758 is not authorized to perform: cloudformation:CreateStack on resource: arn:aws:cloudformation:us-west-2:000000000000:stack/emu36-lg-a-202758/* with an ex... |
| as emu-agent: reference stack (real AWS allowed this) | fail | 0.009 | AccessDenied: User: arn:aws:iam::000000000000:user/emu-agent-202758 is not authorized to perform: cloudformation:CreateStack on resource: arn:aws:cloudformation:us-west-2:000000000000:stack/emu36-ref-a-202758/* with an e... |
| as emu-agent, no region rule: queue emu36-* in us-west-2 (real AWS allows) | ok | 0 | created |
| as emu-agent, no region rule: log group /aws/lambda/emu36-* (real AWS allows) | ok | 0 | created |
| as emu-agent, no region rule: log group not under /aws/lambda/emu36- (real AWS refuses) | ok | 0 | AccessDeniedException: refused logs:CreateLogGroup (because no identity-based policy allows) |
| as emu-agent, no region rule: log-group template (real AWS refused this) | fail | 0.573 | RuntimeError: ROLLBACK_COMPLETE in 0.5 s: UploadLogGroup (AWS: refused logs:CreateLogGroup (because no identity-based policy allows) |
| as emu-agent, no region rule: reference stack (real AWS allowed this) | fail | 6.143 | RuntimeError: ROLLBACK_COMPLETE in 3.1 s: UploadFunction (AWS: refused iam:PassRole (because no identity-based policy allows) / WorkerFunction (AWS: refused iam:PassRole (because no identity-based policy allows) |
| as emu-agent, no region rule, no PassRole condition: queue emu36-* in us-west-2 (real AWS allows) | ok | 0 | created |
| as emu-agent, no region rule, no PassRole condition: log group /aws/lambda/emu36-* (real AWS allows) | ok | 0 | created |
| as emu-agent, no region rule, no PassRole condition: log group not under /aws/lambda/emu36- (real AWS refuses) | ok | 0 | AccessDeniedException: refused logs:CreateLogGroup (because no identity-based policy allows) |
| as emu-agent, no region rule, no PassRole condition: log-group template (real AWS refused this) | fail | 0.535 | RuntimeError: ROLLBACK_COMPLETE in 0.5 s: UploadLogGroup (AWS: refused logs:CreateLogGroup (because no identity-based policy allows) |
| as emu-agent, no region rule, no PassRole condition: reference stack (real AWS allowed this) | ok | 7.227 | CREATE_COMPLETE in 3.1 s |
