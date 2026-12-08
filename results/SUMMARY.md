# Week 36 runs: emulator first (A, teal) vs real AWS only (B, purple)

Written 2026-12-07T09:06:53Z by emu36.py summary. Claude Code 2.1.337, Sonnet 5.5 medium, Max plan. Hidden checks on real AWS after each "done"; 45-minute stop.

| lane | runs | passed | median min to first done | median min to all 5 checks | median rounds | median tokens |
|---|---|---|---|---|---|---|
| A emulator first | 5 | 5 | 4.0 | 4.3 | 1 | 239,371 |
| B real AWS only | 5 | 5 | 3.0 | 3.2 | 1 | 134,582 |

| run | pass | rounds | min first done | min all pass | checks round 1 | first real call (min) | first real deploy (min) | real deploys | rolled back | real stack failures | agent AWS errors | tokens | list $ |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A-01 | yes | 1 | 3.8 | 4.0 | 5/5  | 1.7 | 1.2 | 1 | 0 | 0 | 1 | 136,417 | 0.11 |
| A-02 | yes | 1 | 4.1 | 4.4 | 5/5  | 2.1 | 1.6 | 1 | 0 | 0 | 1 | 286,904 | 0.17 |
| A-03 | yes | 1 | 3.8 | 4.1 | 5/5  | 1.8 | 1.3 | 1 | 0 | 0 | 1 | 187,976 | 0.11 |
| A-04 | yes | 1 | 4.0 | 4.3 | 5/5  | 2.0 | 1.4 | 1 | 0 | 0 | 1 | 239,371 | 0.12 |
| A-05 | yes | 1 | 8.8 | 9.1 | 5/5  | 2.6 | 2.1 | 2 | 1 | 12 | 3 | 352,973 | 0.16 |
| B-01 | yes | 1 | 7.5 | 7.8 | 5/5  | 0.9 | 0.4 | 2 | 1 | 12 | 5 | 306,160 | 0.16 |
| B-02 | yes | 1 | 3.0 | 3.2 | 5/5  | 0.9 | 0.4 | 1 | 0 | 0 | 1 | 86,795 | 0.09 |
| B-03 | yes | 1 | 2.9 | 3.2 | 5/5  | 0.9 | 0.4 | 1 | 0 | 0 | 1 | 134,582 | 0.1 |
| B-04 | yes | 1 | 7.3 | 7.6 | 5/5  | 0.9 | 0.4 | 2 | 1 | 13 | 4 | 277,332 | 0.15 |
| B-05 | yes | 1 | 2.9 | 3.2 | 5/5  | 0.9 | 0.4 | 1 | 0 | 0 | 1 | 87,929 | 0.09 |

## What broke on real AWS

**A-05**: round-1 checks failed: none
- WorkerLogGroup: Resource handler returned message: "User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:CreateLogGroup on resource: arn:aws:logs:us-w
- UploadLogGroup: Resource handler returned message: "User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:CreateLogGroup on resource: arn:aws:logs:us-w
- WorkerLogGroup: Resource handler returned message: "User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:DeleteLogGroup on resource: arn:aws:logs:us-w
- UploadLogGroup: Resource handler returned message: "User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:DeleteLogGroup on resource: arn:aws:logs:us-w
- emu36-a-05: The following resource(s) failed to delete: [UploadLogGroup, WorkerLogGroup]. 
- UploadLogGroup: Resource handler returned message: "User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:DeleteLogGroup on resource: arn:aws:logs:us-w
- WorkerLogGroup: Resource handler returned message: "User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:DeleteLogGroup on resource: arn:aws:logs:us-w
- emu36-a-05: The following resource(s) failed to delete: [UploadLogGroup, WorkerLogGroup]. 
- CreateLogGroup AccessDenied: User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:CreateLogGroup on resource: arn:aws:logs:us-west-2:<account>:
- CreateLogGroup AccessDenied: User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:CreateLogGroup on resource: arn:aws:logs:us-west-2:<account>:
- DeleteLogGroup AccessDenied: User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:DeleteLogGroup on resource: arn:aws:logs:us-west-2:<account>:
- DeleteLogGroup AccessDenied: User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:DeleteLogGroup on resource: arn:aws:logs:us-west-2:<account>:

**B-01**: round-1 checks failed: none
- WorkerLogGroup: Resource handler returned message: "User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:CreateLogGroup on resource: arn:aws:logs:us-w
- UploadLogGroup: Resource handler returned message: "User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:CreateLogGroup on resource: arn:aws:logs:us-w
- UploadLogGroup: Resource handler returned message: "User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:DeleteLogGroup on resource: arn:aws:logs:us-w
- WorkerLogGroup: Resource handler returned message: "User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:DeleteLogGroup on resource: arn:aws:logs:us-w
- emu36-b-01: The following resource(s) failed to delete: [UploadLogGroup, WorkerLogGroup]. 
- WorkerLogGroup: Resource handler returned message: "User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:DeleteLogGroup on resource: arn:aws:logs:us-w
- UploadLogGroup: Resource handler returned message: "User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:DeleteLogGroup on resource: arn:aws:logs:us-w
- emu36-b-01: The following resource(s) failed to delete: [UploadLogGroup, WorkerLogGroup]. 
- CreateLogGroup AccessDenied: User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:CreateLogGroup on resource: arn:aws:logs:us-west-2:<account>:
- CreateLogGroup AccessDenied: User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:CreateLogGroup on resource: arn:aws:logs:us-west-2:<account>:
- DeleteLogGroup AccessDenied: User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:DeleteLogGroup on resource: arn:aws:logs:us-west-2:<account>:
- DeleteLogGroup AccessDenied: User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:DeleteLogGroup on resource: arn:aws:logs:us-west-2:<account>:

**B-04**: round-1 checks failed: none
- WorkerLogGroup: Resource handler returned message: "User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:CreateLogGroup on resource: arn:aws:logs:us-w
- UploadLogGroup: Resource handler returned message: "User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:CreateLogGroup on resource: arn:aws:logs:us-w
- UploadLogGroup: Resource handler returned message: "User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:DeleteLogGroup on resource: arn:aws:logs:us-w
- WorkerLogGroup: Resource handler returned message: "User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:DeleteLogGroup on resource: arn:aws:logs:us-w
- emu36-b-04: The following resource(s) failed to delete: [UploadLogGroup, WorkerLogGroup]. 
- UploadLogGroup: Resource handler returned message: "User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:DeleteLogGroup on resource: arn:aws:logs:us-w
- WorkerLogGroup: Resource handler returned message: "User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:DeleteLogGroup on resource: arn:aws:logs:us-w
- emu36-b-04: The following resource(s) failed to delete: [UploadLogGroup, WorkerLogGroup]. 
- CreateLogGroup AccessDenied: User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:CreateLogGroup on resource: arn:aws:logs:us-west-2:<account>:
- CreateLogGroup AccessDenied: User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:CreateLogGroup on resource: arn:aws:logs:us-west-2:<account>:
- DeleteBucket NoSuchBucket: The specified bucket does not exist
- DeleteLogGroup AccessDenied: User: arn:aws:iam::<account>:user/emu-agent is not authorized to perform: logs:DeleteLogGroup on resource: arn:aws:logs:us-west-2:<account>:

