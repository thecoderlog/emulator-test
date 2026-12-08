## How to work: emulator first

AWS Emulator runs on this Mac at `https://127.0.0.1:9297`: profile `emu` (`aws ... --profile emu`, or
`boto3.Session(profile_name="emu")`). It emulates S3, DynamoDB, SQS, Lambda, API Gateway, IAM and CloudFormation,
and it costs nothing. Its TLS certificate is `~/.aws/emulator/9297/ca.pem` (for curl: `--cacert`).

Build and test everything on the emulator first. Deploy to real AWS only when it works on the emulator.
