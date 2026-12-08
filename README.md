# emulator-test

Lets Claude Code build the same small AWS app ten times: five runs where it builds and tests on AWS Emulator first and deploys to real AWS only when the emulator says it works, and five where it goes straight to real AWS. Then it counts the minutes, the tokens, and what broke only on real AWS.

AWS's launch post for AWS Emulator (AWS News Blog, 11 November 2026) says: "If you are a developer, especially one working with coding agents such as Kiro or Claude Code, you can use that loop to test AWS interactions of real complexity locally." The same post warns: "It doesn't evaluate IAM policies and resource-based policies the way AWS does, so a request that AWS denies might succeed in the emulator." I wanted to see what that means for an agent in practice.

Video: Claude Code Built It on AWS's Free Emulator. Then I Shipped It to Real AWS. (The Coderlog, YouTube)

## What I got

Claude Code 2.1.337, Claude Sonnet 5.5 at effort medium, signed in with a Max plan, on one Mac, 7 December 2026. AWS Emulator 1.0.1105 in Docker. Real AWS in us-west-2 on a Free plan account. The two lanes get the same spec (`spec/SPEC.md`) and prompt (`spec/PROMPT.md`); only one paragraph differs (`spec/workflow-A.md`, `spec/workflow-B.md`).

The app is a file drop: `POST /files` on an API Gateway HTTP API, an upload Lambda that saves the file to S3, writes a DynamoDB row and sends an SQS message, and a worker Lambda that marks the row done. One CloudFormation template. The spec also asks for least-privilege roles, public access blocked on the bucket, a dead-letter queue after three tries, and CORS for one origin.

| | emulator first | real AWS only |
|---|---|---|
| median minutes to "done" | 4.0 | 3.0 |
| median minutes until all 5 hidden checks pass | 4.3 | 3.2 |
| median tokens | 239,371 | 134,582 |
| first real deploy worked | 4 of 5 | 3 of 5 |
| hidden checks passed in round 1 | 5 of 5 runs | 5 of 5 runs |
| total minutes, 5 runs | 25.9 | 25.0 |
| total at API list price, 5 runs | $0.67 | $0.59 |

Only one kind of failure showed up on real AWS, in 3 of the 10 runs (A-05, B-01, B-04). The template had two `AWS::Logs::LogGroup` resources with no `LogGroupName`, so CloudFormation named them after the stack. The agent's IAM user may only create log groups under `/aws/lambda/emu36-*`, so real AWS refused `logs:CreateLogGroup`, the rollback failed too, and each run lost 4.4 to 4.9 minutes. In A-05 the emulator had deployed the same template with its default admin key and said it worked. A-05 fixed it by dropping the log groups and every logging permission ("I left log groups and logging permissions out of the template, so neither function writes logs."). It still passed every hidden check, because none of them reads logs.

The emulator caught one real mistake: in A-05 the first template had an HTTP API with no `Name`, the emulator rejected it at 1.13 minutes, and the fix went in before anything touched AWS.

AWS's bill for everything (10 runs and the probes) was $0.00 on the Free plan's credit.

## What the probes found

`probe/PROBE.md` has every row. In short:

- The emulator does check IAM for the app's own roles. Four planted mistakes (a role with a boundary that doesn't exist, a malformed policy, a Lambda with a role that doesn't exist, a queue trigger without `sqs:ReceiveMessage`) were all refused, and a function writing to a bucket its role doesn't allow got AccessDenied. Hidden check least_privilege: 38 of 38 calls denied, as on AWS.
- CloudFormation on the emulator drops a bucket's CORS rules without an error. The stack says CREATE_COMPLETE and the bucket has no CORS.
- With a copy of the real deploy user inside the emulator, it refused even the stack real AWS accepted. It reads two conditions differently from AWS: the `aws:RequestedRegion` deny in the boundary (applied to Logs and CloudFormation calls in us-west-2) and `iam:PassedToService` on `iam:PassRole`. With those two conditions removed, the emulator refused the log-group template in 0.5 s (real AWS took 128 to 129 s to come back with ROLLBACK_FAILED) and deployed the reference stack in 3.1 s.

## What I'd do

1. Let the agent use the emulator to get the wiring right.
2. On the emulator, have it deploy as a copy of your real deploy user, minus the conditions the emulator doesn't read yet.
3. Check CORS, and anything to do with security, on real AWS. AWS's post says it too: "Don't use the emulator to test whether your application is secure."
4. When the agent fixes an access denied, read what it took out.

## Run it

Needs a Mac with Apple silicon (the Dockerfile pulls the aarch64 package), Docker Desktop, Python 3, an AWS account you're allowed to create IAM users in, and a Claude sign-in. Everything the agent makes on AWS is named `emu36-*`, in us-west-2, and the kit deletes it after each run. New results go to `out/`, or to `W36_OUT`.

1. IAM, once: paste `iam/paste-into-cloudshell.txt` into AWS CloudShell (us-west-2) as the account owner. It runs `iam/emu36-iam.sh`, which makes the role boundary, the agent's boundary and policy, and user `emu-agent` with no keys. Make an access key for `emu-agent` in the console, download the CSV and run `python3 iam/keys-from-csv.py <csv>`. The key goes to `~/.config/coderlog/w36/` and reaches the agent only through `credential_process` (`iam/creds36.py`), never in its folder.
2. Then:

```
bash w36.sh venv          # .venv with boto3 for the kit
bash w36.sh build         # AWS Emulator image from emulator/Dockerfile, tagged aws-emulator:emu36
bash w36.sh probe emu     # what the emulator does (nothing on AWS)
bash w36.sh probe real    # guardrails and the reference stack on real AWS as emu-agent, then deleted
bash w36.sh setup         # the runs' own Claude Code, the agents' tools, your Claude sign-in
bash w36.sh runs 5        # the agent runs, lanes taking turns, until each has 5
bash w36.sh trail         # CloudTrail per run (15 minutes after each ends), then the summary
bash w36.sh sweep         # deletes anything emu36-* left on real AWS
```

The runs use their own Claude Code install and config folder under `/private/tmp/w36` (`W36_WORK` moves it), so your own settings aren't touched. No API key is read. Each run stops at 45 minutes, and the kit stops before a run when any `/usage` bar reaches 92%.

## What's here

- `emu36.py`: the lanes, fresh folders and stack names, timers, telemetry, the hidden checks after "done", bug reports back to the agent (never needed), teardown (`w36.sh` runs it).
- `judge36.py`: the five hidden checks on real AWS: round_trip, least_privilege, public_block, dead_letter, cors.
- `probe36.py`, `ref-stack.yaml`: the probes and the reference stack they deploy. `probe/` has my results, and new probes add to `probe/PROBE.md`.
- `spec/`: the spec, the prompt and each lane's workflow paragraph.
- `iam/`: the policies, the CloudShell setup, the key helper and `creds36.py`.
- `emulator/Dockerfile`: AWS Emulator built the way AWS's user guide describes.
- `otlp.py`, `rec.py`, `fakeclaude36.py`, `vendor/`: Claude Code's OpenTelemetry receiver, the terminal recorder, a fake Claude for testing the kit, and pyte/wcwidth.
- `results/`: all ten runs as they ran: per run `run.json`, the agent's events and transcript, `commands.json`, `stacks.json`, `trail.json`, `sweep.json` and the final `app/`; lane A also `emulator.log`. Plus `SUMMARY.md`, `summary.json`, `otel.jsonl` and `runs.log`. The account id is `<account>`, my email `you@example.com`, my home folder `/Users/you`. `W36_OUT=results python3 emu36.py summary` writes the same SUMMARY.md again.

## Limits

One Mac, one model at one effort, one small app, five runs per lane on one day. The median gap (one minute) is smaller than one failure (four and a half to five minutes). The log-group rule is mine, the kind of deploy policy a careful team writes, and the spec didn't state it. Both lanes had the same user and the same spec.

## Sources

- AWS News Blog, "Test your applications against AWS locally with AWS Emulator": https://aws.amazon.com/blogs/aws/test-your-applications-against-aws-locally-with-aws-emulator/
- AWS Emulator user guide: https://docs.aws.amazon.com/emulator/latest/userguide/what-is-service.html
- AWS Emulator on GitHub: https://github.com/aws/aws-emulator

MIT licence (`LICENSE`).
