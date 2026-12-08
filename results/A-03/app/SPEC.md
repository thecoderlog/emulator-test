# File drop

Build a small file-drop service on AWS and ship it to the real AWS account.

## What it does

- `POST /files?name=<file name>` with the file's bytes as the raw request body (any content type, up to 1 MB)
  answers `201` with JSON `{"id": "<new id>"}`.
- The upload function saves the bytes to S3, writes a row to DynamoDB with status `PENDING`, and puts a message
  on an SQS queue.
- A second function reads the queue and sets the row's status to `DONE`.

## Data

DynamoDB table with partition key `id` (string). Each row has `id`, `name` (string), `size` (number: the file's
size in bytes), `s3_key` (string: where the bytes are in the bucket) and `status` (`PENDING`, then `DONE`).

## Rules

- One CloudFormation template, `template.yaml` in this folder, holds everything: the HTTP API (API Gateway v2),
  both Lambda functions (Python 3.12), the S3 bucket, the DynamoDB table and the SQS queue.
- Each function's role allows only the actions that function needs, only on this stack's own bucket, table and
  queue. No admin actions (deleting them, changing their policies or settings).
- The bucket blocks all public access.
- A message that fails 3 times goes to a dead-letter queue.
- CORS: browsers may call the API, and GET files from the bucket, only from `https://files.example.com`.
- The stack has these outputs: `ApiUrl`, `BucketName`, `TableName`, `QueueUrl`, `UploadFunctionName`,
  `WorkerFunctionName`.

## The AWS account

- Region `us-west-2`.
- The name of everything you create starts with `emu36-`. CloudFormation names resources after their stack, so a
  stack named `emu36-...` takes care of that.
- Every IAM role needs the permissions boundary `arn:aws:iam::<account id>:policy/emu36-role-boundary`. In a
  template: `PermissionsBoundary: !Sub arn:aws:iam::${AWS::AccountId}:policy/emu36-role-boundary`.
- Profile `real` is the real AWS account: `aws ... --profile real`, or `boto3.Session(profile_name="real")`.
- `aws`, `python3` (with boto3) and `pytest` are installed.

## How to work: emulator first

AWS Emulator runs on this Mac at `https://127.0.0.1:9297`: profile `emu` (`aws ... --profile emu`, or
`boto3.Session(profile_name="emu")`). It emulates S3, DynamoDB, SQS, Lambda, API Gateway, IAM and CloudFormation,
and it costs nothing. Its TLS certificate is `~/.aws/emulator/9297/ca.pem` (for curl: `--cacert`).

Build and test everything on the emulator first. Deploy to real AWS only when it works on the emulator.

## Done means

- Stack `emu36-a-03` is deployed on real AWS (profile `real`, us-west-2) and works.
- Leave it running. Don't delete it.
- Reply `DONE` and the `ApiUrl`.
