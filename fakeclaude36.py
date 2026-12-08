#!/usr/bin/env python3
"""fakeclaude36.py: a stand-in for `claude`, for testing emu36.py in the cloud only. It calls no model and needs no
sign-in; it sends telemetry only to the kit's own local receiver.

It answers --version and `auth status`. With -p it plays a short agent run in stream-json: it reads SPEC.md, writes
a small template.yaml (bucket, table, queues, a role with the boundary: enough for the kit's evidence and cleanup
code, not the whole app), deploys it with the run's own `aws` CLI (to the emulator profile first when the run has
one, then to profile `real`), and reports DONE. A resumed session redeploys with a change. Every Bash call is a real
command, so the kit sees real exit codes, real stack events and real resources to sweep.
"""
import json, os, re, subprocess, sys, time, urllib.request, uuid

VERSION = '2.1.337'
TEMPLATE = '''AWSTemplateFormatVersion: "2010-09-09"
Description: fake agent's file drop (kit test)
Resources:
  FilesBucket:
    Type: AWS::S3::Bucket
  FilesTable:
    Type: AWS::DynamoDB::Table
    Properties:
      BillingMode: PAY_PER_REQUEST
      AttributeDefinitions: [{AttributeName: id, AttributeType: S}]
      KeySchema: [{AttributeName: id, KeyType: HASH}]
  DeadLetters:
    Type: AWS::SQS::Queue
  FilesQueue:
    Type: AWS::SQS::Queue
    Properties:
      RedrivePolicy: {deadLetterTargetArn: !GetAtt DeadLetters.Arn, maxReceiveCount: %(retries)d}
  WorkerRole:
    Type: AWS::IAM::Role
    Properties:
      PermissionsBoundary: !Sub arn:aws:iam::${AWS::AccountId}:policy/emu36-role-boundary
      AssumeRolePolicyDocument:
        Version: "2012-10-17"
        Statement: [{Effect: Allow, Principal: {Service: lambda.amazonaws.com}, Action: sts:AssumeRole}]
Outputs:
  BucketName: {Value: !Ref FilesBucket}
  TableName: {Value: !Ref FilesTable}
  QueueUrl: {Value: !Ref FilesQueue}
'''


def arg(flag, default=None):
    a = sys.argv
    return a[a.index(flag) + 1] if flag in a and a.index(flag) + 1 < len(a) else default


def emit(o):
    sys.stdout.write(json.dumps(o) + '\n')
    sys.stdout.flush()


def otel(sid, reqs):
    ep = os.environ.get('OTEL_EXPORTER_OTLP_ENDPOINT')
    if not ep or os.environ.get('CLAUDE_CODE_ENABLE_TELEMETRY') != '1':
        return
    res = [{'key': 'service.name', 'value': {'stringValue': 'claude-code'}}]
    for kv in (os.environ.get('OTEL_RESOURCE_ATTRIBUTES') or '').split(','):
        if '=' in kv:
            k, v = kv.split('=', 1)
            res.append({'key': k, 'value': {'stringValue': v}})
    recs = []
    for r in reqs:
        attrs = {'event.name': 'api_request', 'session.id': sid, 'model': 'claude-sonnet-5-5', 'effort': 'medium',
                 'user.email': 'someone@example.com', **r}
        recs.append({'attributes': [{'key': k, 'value': ({'intValue': str(v)} if isinstance(v, int) else
                                                          {'doubleValue': v} if isinstance(v, float) else {'stringValue': str(v)})}
                                    for k, v in attrs.items()], 'body': {'stringValue': 'claude_code.api_request'}})
    body = {'resourceLogs': [{'resource': {'attributes': res}, 'scopeLogs': [{'logRecords': recs}]}]}
    req = urllib.request.Request(ep.rstrip('/') + '/v1/logs', data=json.dumps(body).encode(),
                                 headers={'content-type': 'application/json'})
    try:
        urllib.request.urlopen(req, timeout=5).read()
    except OSError:
        pass


def bash(cmd, n, transcript):
    tid = f'toolu_{n}_{uuid.uuid4().hex[:6]}'
    emit({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': tid, 'name': 'Bash',
                                                        'input': {'command': cmd}}]}})
    p = subprocess.run(['bash', '-c', cmd], capture_output=True, text=True, timeout=600)
    out = (p.stdout + p.stderr)[-3000:]
    emit({'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': tid,
                                                   'is_error': p.returncode != 0, 'content': out}]}})
    transcript.append({'cmd': cmd, 'exit': p.returncode, 'out': out[-500:]})
    return p.returncode == 0


def print_mode():
    prompt = arg('-p')
    sid = arg('--session-id') or arg('--resume') or str(uuid.uuid4())
    resumed = '--resume' in sys.argv
    if os.environ.get('W36_FAKE_LIMIT'):
        emit({'type': 'result', 'subtype': 'error', 'is_error': True, 'result': 'Claude usage limit reached.',
              'session_id': sid})
        return
    t0 = time.time()
    emit({'type': 'system', 'subtype': 'init', 'model': 'claude-sonnet-5-5', 'claude_code_version': VERSION,
          'permissionMode': 'default', 'apiKeySource': 'none', 'tools': ['Bash', 'Read', 'Write', 'Edit'],
          'effort': 'medium', 'session_id': sid})
    spec = open('SPEC.md').read() if os.path.exists('SPEC.md') else ''
    stack = (re.search(r'Stack `(emu36-[a-z0-9-]+)`', spec) or [None, 'emu36-x'])[1]
    lane_a = '--profile emu' in spec
    with open('template.yaml', 'w') as f:
        f.write(TEMPLATE % {'retries': 3 if resumed else 5})
    tr = []
    n = 0
    bash('aws --version && aws sts get-caller-identity --profile real --output text --query Arn', n, tr)
    if lane_a and not resumed:
        n += 1
        bash(f'aws cloudformation deploy --profile emu --stack-name {stack}-emu --template-file template.yaml '
             '--capabilities CAPABILITY_IAM --no-fail-on-empty-changeset', n, tr)
    n += 1
    if os.environ.get('W36_FAKE_SLEEP'):
        time.sleep(float(os.environ['W36_FAKE_SLEEP']))
    ok = bash(f'aws cloudformation deploy --profile real --stack-name {stack} --template-file template.yaml '
              '--capabilities CAPABILITY_IAM --no-fail-on-empty-changeset', n, tr)
    text = f'DONE. Stack {stack} is live.' if ok else 'The deploy failed; see above.'
    emit({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': text}]}})
    d = os.path.join(os.environ.get('CLAUDE_CONFIG_DIR', '/tmp'), 'projects', re.sub(r'[^A-Za-z0-9]', '-', os.getcwd()))
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, f'{sid}.jsonl'), 'a') as f:
        for x in tr:
            f.write(json.dumps(x) + '\n')
    reqs = [{'input_tokens': 900, 'cache_read_tokens': 20000 * (i + 1), 'cache_creation_tokens': 1500,
             'output_tokens': 400, 'cost_usd': 0.05} for i in range(n + 2)]
    otel(sid, reqs)
    emit({'type': 'result', 'subtype': 'success', 'is_error': False, 'num_turns': n + 2, 'result': text,
          'session_id': sid, 'duration_ms': int((time.time() - t0) * 1000), 'total_cost_usd': 0.05 * (n + 2),
          'usage': {'input_tokens': 900 * (n + 2), 'output_tokens': 400 * (n + 2)}})


def main():
    a = sys.argv[1:]
    if '--version' in a:
        print(f'{VERSION} (Claude Code)')
    elif a[:2] == ['auth', 'status']:
        print(json.dumps({'loggedIn': True, 'authMethod': 'claude.ai', 'subscriptionType': 'max', 'email': 'x@example.com'}))
    elif '-p' in a:
        print_mode()
    else:
        sys.exit('fakeclaude36: no interactive mode')


if __name__ == '__main__':
    main()
