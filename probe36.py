#!/usr/bin/env python3
"""probe36.py: week 36's probe. Two questions before any agent runs:
  1. What does AWS Emulator actually run? Lambda code (Python, Node), an HTTP API you can call, an SQS queue that
     triggers a function, a whole CloudFormation stack? The answers decide the app the agents build.
  2. Can user emu-agent deploy our reference stack on real AWS, and do the hidden checks pass on it (and do the
     guardrails refuse what they should)?

  python3 probe36.py emu     against the emulator on https://127.0.0.1:9297 (Docker on this Mac). Uses only the
                             emulator's own credentials; any real AWS variables are removed first. Creates nothing
                             on AWS.
  python3 probe36.py deployer  against the emulator again, but deploying as a copy of emu-agent made inside the
                             emulator with the same policies: does it then refuse what real AWS refused?
  python3 probe36.py deployer2 the follow-up: the same copy, and a second one whose boundary lacks the region rule
                             (the emulator applied it to us-west-2 calls): does it then refuse only what AWS refused?
  python3 probe36.py real    as IAM user emu-agent (profile emu36-agent in ~/.config/coderlog/w36/), us-west-2:
                             the guardrail calls that must be refused (anything that slips through is deleted at
                             once), then our reference stack: deploy, hidden checks, delete. Free tier, about $0.

Writes probe/<mode>-<utc>.json and adds a section to probe/PROBE.md. Needs boto3 (bash w36.sh makes .venv).
"""
import io, json, os, ssl, sys, time, traceback, uuid, zipfile
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import judge36  # noqa: E402

OUT = os.path.join(HERE, 'probe')
REGION = os.environ.get('W36_REGION', 'us-west-2')
PORT = int(os.environ.get('W36_EMU_PORT', '9297'))
EMU_DIR = os.path.expanduser(f'~/.aws/emulator/{PORT}')
REAL_DIR = os.path.expanduser(os.environ.get('W36_AWS_DIR', '~/.config/coderlog/w36'))
PROFILE = 'emu36-agent'
SCRUB = ('AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'AWS_SESSION_TOKEN', 'AWS_SECURITY_TOKEN', 'AWS_PROFILE',
         'AWS_DEFAULT_PROFILE', 'AWS_ENDPOINT_URL', 'AWS_CA_BUNDLE', 'AWS_SHARED_CREDENTIALS_FILE', 'AWS_CONFIG_FILE',
         'AWS_ROLE_ARN', 'AWS_WEB_IDENTITY_TOKEN_FILE')
TRUST = json.dumps({'Version': '2012-10-17', 'Statement': [{'Effect': 'Allow', 'Principal': {
    'Service': 'lambda.amazonaws.com'}, 'Action': 'sts:AssumeRole'}]})


def utc():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def log(msg):
    print(f'[{time.strftime("%H:%M:%S")}] {msg}', flush=True)


def short(v, n=400):
    try:
        s = v if isinstance(v, str) else json.dumps(v, default=str)
    except Exception:
        s = repr(v)
    return s if len(s) <= n else s[:n] + '...'


def err(e):
    r = getattr(e, 'response', None)
    if isinstance(r, dict) and 'Error' in r:
        code = r['Error'].get('Code', '')
        status = (r.get('ResponseMetadata') or {}).get('HTTPStatusCode')
        return {'error': f"{code}: {r['Error'].get('Message', '')}"[:400], 'code': code, 'http': status,
                'not_implemented': status == 501 or code == 'NotImplemented'}
    return {'error': f'{type(e).__name__}: {str(e)[:400]}', 'code': type(e).__name__}


class Probe:
    def __init__(self, mode):
        self.mode, self.steps, self.facts, self.t0 = mode, [], {'mode': mode, 'started': utc()}, time.time()

    def run(self, name, fn, *a, **kw):
        t, rec = time.time(), {'step': name}
        try:
            val = fn(*a, **kw)
            rec.update(ok=True, detail=short(val))
        except Exception as e:
            val = None
            rec.update(ok=False, **err(e))
            if not getattr(e, 'response', None) and not isinstance(e, (TimeoutError, RuntimeError)):
                rec['trace'] = traceback.format_exc()[-600:]
        rec['secs'] = round(time.time() - t, 3)
        self.steps.append(rec)
        mark = 'ok ' if rec['ok'] else ('501' if rec.get('not_implemented') else 'NO ')
        log(f"{mark} {name} ({rec['secs']} s) {rec.get('detail') or rec.get('error', '')}"[:400])
        return val

    def mask(self, text):
        """The real account id never goes into a file (it is <account> there)."""
        return text.replace(self.facts['_acct'], '<account>') if self.facts.get('_acct') else text

    def note(self, name, ok, detail):
        self.steps.append({'step': name, 'ok': ok, 'detail': short(detail), 'secs': 0})
        log(f"{'ok ' if ok else 'NO '} {name} {short(detail, 300)}")

    def save(self):
        os.makedirs(OUT, exist_ok=True)
        self.facts['finished'] = utc()
        self.facts['minutes'] = round((time.time() - self.t0) / 60, 1)
        stamp = self.facts['started'].replace(':', '').replace('-', '')
        path = os.path.join(OUT, f'{self.mode}-{stamp}.json')
        with open(path, 'w') as f:
            f.write(self.mask(json.dumps({'facts': {k: v for k, v in self.facts.items() if k != '_acct'}, 'steps': self.steps}, indent=1, default=str)))
        lines = [f"\n## {self.mode} probe, {self.facts['started']} ({self.facts['minutes']} min)\n"]
        for k, v in self.facts.items():
            if k not in ('mode', 'started', 'finished', 'minutes', '_acct'):
                lines.append(f'- {k}: {short(v, 300)}')
        lines += ['', '| step | result | secs | detail |', '|---|---|---|---|']
        for s in self.steps:
            res = 'ok' if s['ok'] else ('501' if s.get('not_implemented') else 'fail')
            det = (s.get('detail') if s['ok'] else s.get('error', s.get('detail', ''))) or ''
            lines.append(f"| {s['step']} | {res} | {s['secs']} | {short(det, 220).replace('|', '/').replace(chr(10), ' ')} |")
        with open(os.path.join(OUT, 'PROBE.md'), 'a') as f:
            f.write(self.mask('\n'.join(lines) + '\n'))
        log(f'wrote {path} and probe/PROBE.md')
        return path


# ------------------------------------------------------------------ helpers
def zip_code(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, src in files.items():
            zi = zipfile.ZipInfo(name, date_time=(2026, 12, 7, 0, 0, 0))
            zi.external_attr = 0o644 << 16
            z.writestr(zi, src)
    return b.getvalue()


def wait_function(lam, name, timeout=60):
    t = time.time()
    while time.time() - t < timeout:
        c = lam.get_function_configuration(FunctionName=name)
        st = c.get('State')
        if st in (None, 'Active', 'Failed'):
            if st == 'Failed':
                raise RuntimeError(f"function {name} Failed: {c.get('StateReason')}")
            return st or 'no State field'
        time.sleep(1)
    raise TimeoutError(f'function {name} not Active after {timeout} s')


def invoke(lam, name, payload):
    r = lam.invoke(FunctionName=name, InvocationType='RequestResponse', LogType='Tail',
                   Payload=json.dumps(payload).encode())
    body = r['Payload'].read().decode(errors='replace')
    res = {'status': r.get('StatusCode'), 'payload': body[:1500]}
    if r.get('FunctionError'):
        res['function_error'] = r['FunctionError']
        if r.get('LogResult'):
            import base64
            res['log_tail'] = base64.b64decode(r['LogResult']).decode(errors='replace')[-800:]
        raise RuntimeError(short(res, 1500))
    return res


def wait_stack(cfn, name, timeout, every):
    t = time.time()
    while True:
        s = cfn.describe_stacks(StackName=name)['Stacks'][0]
        st = s['StackStatus']
        if not st.endswith('_IN_PROGRESS'):
            return st, round(time.time() - t, 1), s
        if time.time() - t > timeout:
            raise TimeoutError(f'stack {name} still {st} after {timeout} s')
        time.sleep(every)


def stack_failures(cfn, name):
    out = []
    for ev in cfn.describe_stack_events(StackName=name)['StackEvents']:
        if ev.get('ResourceStatus', '').endswith('FAILED'):
            out.append(f"{ev['LogicalResourceId']} ({ev['ResourceType']}): {ev.get('ResourceStatusReason', '')[:300]}")
    return out


FN_PURE = '''import json, os, sys
def handler(event, context):
    env = {k: (v if not any(s in k for s in ('KEY', 'SECRET', 'TOKEN')) else '<set>')
           for k, v in os.environ.items() if k.startswith(('AWS_', 'LAMBDA_', '_HANDLER')) or k in ('PATH', 'HOME')}
    try:
        import boto3
        b = boto3.__version__
    except Exception as e:
        b = 'missing (' + type(e).__name__ + ')'
    return {'ok': True, 'python': sys.version.split()[0], 'boto3': b, 'event': event, 'env': env,
            'cwd': os.getcwd(), 'uid': os.getuid()}
'''
FN_SDK = '''import json, os
def handler(event, context):
    try:
        import boto3
    except Exception as e:
        return {'ok': False, 'error': 'import boto3: ' + repr(e)}
    s3, out = boto3.client('s3'), {}
    for label in ('own', 'other'):
        try:
            s3.put_object(Bucket=event[label], Key='from-lambda.txt', Body=b'hi')
            out[label] = 'written'
        except Exception as e:
            out[label] = type(e).__name__ + ': ' + str(e)[:200]
    return {'ok': True, 'put': out, 'endpoint': os.environ.get('AWS_ENDPOINT_URL')}
'''
FN_API = '''import json
def handler(event, context):
    return {'statusCode': 201, 'headers': {'content-type': 'application/json'},
            'body': json.dumps({'id': 'probe', 'got': len(event.get('body') or ''), 'route': event.get('routeKey'),
                                'version': event.get('version')})}
'''
FN_MARK = '''import json, os
def handler(event, context):
    recs = event.get('Records') or []
    print('emu36-mark', len(recs), json.dumps([r.get('body') for r in recs]))
    try:
        import boto3
        ddb = boto3.client('dynamodb')
        for r in recs:
            ddb.put_item(TableName=os.environ['TABLE'], Item={'id': {'S': 'mark-' + r['messageId']},
                                                             'body': {'S': r.get('body', '')}})
    except ImportError:
        pass
    return {'n': len(recs)}
'''
FN_NODE = 'exports.handler = async (event) => ({ ok: true, node: process.version });\n'
SAM_TPL = '''Transform: AWS::Serverless-2016-10-31
Resources:
  Fn:
    Type: AWS::Serverless::Function
    Properties:
      Runtime: python3.12
      Handler: index.handler
      InlineCode: |
        def handler(event, context):
            return 'sam ok'
Outputs:
  FnName:
    Value: !Ref Fn
'''


# ------------------------------------------------------------------ the emulator
def emu_env():
    for k in SCRUB:
        os.environ.pop(k, None)
    os.environ.update({
        'AWS_ENDPOINT_URL': f'https://127.0.0.1:{PORT}',
        'AWS_SHARED_CREDENTIALS_FILE': f'{EMU_DIR}/emulator_credentials', 'AWS_CONFIG_FILE': f'{EMU_DIR}/config',
        'AWS_CA_BUNDLE': f'{EMU_DIR}/ca.pem', 'AWS_EC2_METADATA_DISABLED': 'true',
        'AWS_DISABLE_HOST_PREFIX_INJECTION': 'true', 'AWS_REGION': REGION, 'AWS_DEFAULT_REGION': REGION})


def emu(p):
    if not os.path.exists(f'{EMU_DIR}/ca.pem'):
        sys.exit(f'no {EMU_DIR}/ca.pem: start the emulator first (bash w36.sh up)')
    emu_env()
    import boto3
    from botocore.config import Config
    p.facts['boto3'] = boto3.__version__
    cfg = Config(retries={'max_attempts': 2, 'mode': 'standard'}, connect_timeout=5, read_timeout=120,
                 inject_host_prefix=False)
    s = boto3.Session(region_name=REGION)
    c = lambda n: s.client(n, config=cfg)  # noqa: E731
    ctx = ssl.create_default_context(cafile=f'{EMU_DIR}/ca.pem')
    tag = time.strftime('%H%M%S').lower()
    acct = '000000000000'

    def health():
        st, _, body = judge36.http('GET', f'https://127.0.0.1:{PORT}/__admin/health', ctx=ctx, timeout=10)
        if st != 200:
            raise RuntimeError(f'{st} {body[:200]!r}')
        return body[:200].decode(errors='replace')
    p.run('health', health)
    ident = p.run('sts get-caller-identity', lambda: c('sts').get_caller_identity())
    if ident:
        acct = ident['Account']
        p.facts['emulator_account'] = acct

    # S3
    s3 = c('s3')
    own, other = f'emu36-probe-{tag}', f'emu36-other-{tag}'
    loc = {} if REGION == 'us-east-1' else {'CreateBucketConfiguration': {'LocationConstraint': REGION}}
    p.run('s3 create bucket', lambda: s3.create_bucket(Bucket=own, **loc) and own)
    p.run('s3 create 2nd bucket', lambda: s3.create_bucket(Bucket=other, **loc) and other)
    p.run('s3 put + get object', lambda: (s3.put_object(Bucket=own, Key='a.txt', Body=b'hello'),
                                          s3.get_object(Bucket=own, Key='a.txt')['Body'].read().decode())[1])
    p.run('s3 public access block', lambda: (s3.put_public_access_block(Bucket=own, PublicAccessBlockConfiguration={
        'BlockPublicAcls': True, 'IgnorePublicAcls': True, 'BlockPublicPolicy': True, 'RestrictPublicBuckets': True}),
        s3.get_public_access_block(Bucket=own)['PublicAccessBlockConfiguration'])[1])
    p.run('s3 bucket CORS', lambda: (s3.put_bucket_cors(Bucket=own, CORSConfiguration={'CORSRules': [
        {'AllowedOrigins': [judge36.ORIGIN], 'AllowedMethods': ['GET']}]}),
        s3.get_bucket_cors(Bucket=own)['CORSRules'])[1])

    # DynamoDB
    ddb = c('dynamodb')
    table = f'emu36-probe-{tag}'

    def make_table():
        ddb.create_table(TableName=table, BillingMode='PAY_PER_REQUEST',
                         AttributeDefinitions=[{'AttributeName': 'id', 'AttributeType': 'S'}],
                         KeySchema=[{'AttributeName': 'id', 'KeyType': 'HASH'}])
        t = time.time()
        while ddb.describe_table(TableName=table)['Table']['TableStatus'] != 'ACTIVE':
            if time.time() - t > 30:
                raise TimeoutError('table not ACTIVE after 30 s')
            time.sleep(0.5)
        return f'ACTIVE after {time.time() - t:.2f} s'
    p.run('dynamodb create table', make_table)
    p.run('dynamodb put/update/get', lambda: (
        ddb.put_item(TableName=table, Item={'id': {'S': 'x'}, 'status': {'S': 'PENDING'}}),
        ddb.update_item(TableName=table, Key={'id': {'S': 'x'}}, UpdateExpression='SET #s = :d',
                        ExpressionAttributeNames={'#s': 'status'}, ExpressionAttributeValues={':d': {'S': 'DONE'}}),
        ddb.get_item(TableName=table, Key={'id': {'S': 'x'}}, ConsistentRead=True)['Item'])[2])

    # SQS
    sqs = c('sqs')
    dlq_url = p.run('sqs create dead-letter queue', lambda: sqs.create_queue(QueueName=f'emu36-dlq-{tag}')['QueueUrl'])
    q_url = q_arn = None
    if dlq_url:
        dlq_arn = sqs.get_queue_attributes(QueueUrl=dlq_url, AttributeNames=['QueueArn'])['Attributes']['QueueArn']
        q_url = p.run('sqs create queue with redrive', lambda: sqs.create_queue(
            QueueName=f'emu36-q-{tag}', Attributes={'VisibilityTimeout': '30', 'RedrivePolicy': json.dumps(
                {'deadLetterTargetArn': dlq_arn, 'maxReceiveCount': 3})})['QueueUrl'])
    if q_url:
        p.facts['queue_url_form'] = q_url
        q_arn = sqs.get_queue_attributes(QueueUrl=q_url, AttributeNames=['QueueArn'])['Attributes']['QueueArn']
        p.run('sqs redrive policy kept', lambda: sqs.get_queue_attributes(
            QueueUrl=q_url, AttributeNames=['RedrivePolicy'])['Attributes'].get('RedrivePolicy', 'MISSING'))
        p.run('sqs send + receive', lambda: (sqs.send_message(QueueUrl=q_url, MessageBody='ping'), [
            m['Body'] for m in sqs.receive_message(QueueUrl=q_url, WaitTimeSeconds=2).get('Messages', [])])[1])

    # IAM (the emulator doesn't evaluate it; these show what it accepts)
    iam = c('iam')
    role = p.run('iam create role (own bucket only)', lambda: iam.create_role(
        RoleName=f'emu36-probe-role-{tag}', AssumeRolePolicyDocument=TRUST)['Role']['Arn'])
    if role:
        p.run('iam put role policy', lambda: iam.put_role_policy(
            RoleName=f'emu36-probe-role-{tag}', PolicyName='own-bucket-only', PolicyDocument=json.dumps({
                'Version': '2012-10-17', 'Statement': [{'Effect': 'Allow', 'Action': 's3:PutObject',
                                                        'Resource': f'arn:aws:s3:::{own}/*'}]})) and 'ok')
    p.run('iam role with a boundary that does not exist', lambda: iam.create_role(
        RoleName=f'emu36-probe-bnd-{tag}', AssumeRolePolicyDocument=TRUST,
        PermissionsBoundary=f'arn:aws:iam::{acct}:policy/emu36-no-such-policy')['Role'].get('PermissionsBoundary')
        or 'accepted, boundary dropped')
    p.run('iam malformed policy', lambda: iam.put_role_policy(
        RoleName=f'emu36-probe-role-{tag}', PolicyName='broken', PolicyDocument='{"Version": "2012-10-17", '
        '"Statement": [{"Effect": "Allow", "Action": "s3:NotARealAction", "Resource": "nope"}]}') and 'accepted')
    if role:
        p.run('iam simulate (role on other bucket)', lambda: [
            (e['EvalActionName'], e['EvalDecision']) for e in iam.simulate_principal_policy(
                PolicySourceArn=role, ActionNames=['s3:PutObject'],
                ResourceArns=[f'arn:aws:s3:::{other}/x'])['EvaluationResults']])
    fake_role = f'arn:aws:iam::{acct}:role/emu36-role-that-does-not-exist'

    # Lambda
    lam = c('lambda')

    def make_fn(name, src, runtime='python3.12', handler='index.handler', fname='index.py', env=None, r=None):
        lam.create_function(FunctionName=name, Runtime=runtime, Handler=handler, Role=r or role or fake_role,
                            Code={'ZipFile': zip_code({fname: src})}, Timeout=15,
                            Environment={'Variables': env or {}})
        return wait_function(lam, name)

    fn = f'emu36-pure-{tag}'
    if p.run('lambda create python3.12', make_fn, fn, FN_PURE):
        r = p.run('lambda invoke python3.12 (no SDK)', invoke, lam, fn, {'hello': 'emu36'})
        if r:
            try:
                p.facts['lambda_python'] = json.loads(r['payload'])
            except ValueError:
                p.facts['lambda_python'] = r['payload'][:500]
    p.run('lambda create with a role that does not exist', lambda: make_fn(
        f'emu36-norole-{tag}', FN_PURE, r=fake_role) and 'accepted')
    fn_sdk = f'emu36-sdk-{tag}'
    if p.run('lambda create python3.12 (boto3)', make_fn, fn_sdk, FN_SDK):
        r = p.run('lambda boto3 call from inside (own + other bucket)', invoke, lam, fn_sdk,
                  {'own': own, 'other': other})
        if r:
            p.facts['lambda_sdk'] = r['payload'][:600]
    fn_node = f'emu36-node-{tag}'
    if p.run('lambda create nodejs22.x', make_fn, fn_node, FN_NODE, 'nodejs22.x', 'index.handler', 'index.js'):
        p.run('lambda invoke nodejs22.x', invoke, lam, fn_node, {})

    # HTTP API -> Lambda
    agw = c('apigatewayv2')
    fn_api = f'emu36-api-{tag}'
    route_fn = None
    if p.run('lambda create (for the API)', make_fn, fn_api, FN_API):
        api = p.run('http api create', lambda: agw.create_api(
            Name=f'emu36-probe-{tag}', ProtocolType='HTTP', CorsConfiguration={
                'AllowOrigins': [judge36.ORIGIN], 'AllowMethods': ['POST'], 'AllowHeaders': ['content-type']}))
        if api:
            api_id = api['ApiId']
            endpoint = api.get('ApiEndpoint') or f'https://{api_id}.execute-api.{REGION}.amazonaws.com'
            p.facts['api_endpoint_form'] = api.get('ApiEndpoint')
            fn_arn = lam.get_function_configuration(FunctionName=fn_api)['FunctionArn']
            integ = p.run('http api integration', lambda: agw.create_integration(
                ApiId=api_id, IntegrationType='AWS_PROXY', IntegrationUri=fn_arn,
                PayloadFormatVersion='2.0')['IntegrationId'])
            if integ:
                p.run('http api route POST /files', lambda: agw.create_route(
                    ApiId=api_id, RouteKey='POST /files', Target=f'integrations/{integ}')['RouteId'])
            p.run('http api $default stage', lambda: agw.create_stage(
                ApiId=api_id, StageName='$default', AutoDeploy=True)['StageName'])
            p.run('lambda permission for the API', lambda: lam.add_permission(
                FunctionName=fn_api, StatementId='api', Action='lambda:InvokeFunction',
                Principal='apigateway.amazonaws.com',
                SourceArn=f'arn:aws:execute-api:{REGION}:{acct}:{api_id}/*/*/files') and 'ok')
            route_fn = try_api_routes(p, endpoint, ctx)
            if route_fn:
                p.run('http api CORS preflight', lambda: judge36.cors(s, {'ApiUrl': endpoint, 'BucketName': own},
                                                                     ctx, route_fn))

    # SQS -> Lambda trigger
    if q_arn:
        fn_mark = f'emu36-mark-{tag}'
        if p.run('lambda create (queue worker)', make_fn, fn_mark, FN_MARK, env={'TABLE': table}):
            esm = p.run('event source mapping (queue -> lambda)', lambda: lam.create_event_source_mapping(
                EventSourceArn=q_arn, FunctionName=fn_mark, BatchSize=1)['UUID'])
            if esm:
                p.run('queue message triggers the function', queue_triggers, lam, sqs, ddb, esm, q_url, table)

    # CloudFormation: the reference stack
    cfn = c('cloudformation')
    with open(os.path.join(HERE, 'ref-stack.yaml')) as f:
        tpl = f.read()
    stack = f'emu36-ref-{tag}'
    if p.run('cfn create reference stack', lambda: cfn.create_stack(
            StackName=stack, TemplateBody=tpl, Capabilities=['CAPABILITY_IAM', 'CAPABILITY_NAMED_IAM'],
            Parameters=[{'ParameterKey': 'BoundaryArn', 'ParameterValue': ''}])['StackId']):
        res = p.run('cfn reference stack settles', wait_stack, cfn, stack, 300, 0.5)
        if res:
            st, secs, desc = res
            p.facts['cfn_emulator'] = f'{st} in {secs} s'
            fails = stack_failures(cfn, stack)
            if fails:
                p.note('cfn failed resources', False, fails)
            if st == 'CREATE_COMPLETE':
                out = {o['OutputKey']: o['OutputValue'] for o in desc.get('Outputs') or []}
                p.facts['cfn_outputs'] = out
                listed = p.run('cfn resources listed', lambda: sorted(
                    r['ResourceType'] for r in cfn.list_stack_resources(StackName=stack)['StackResourceSummaries']))
                if listed is not None:
                    p.facts['cfn_resources'] = len(listed)
                for chk in judge36.run_all(s, out, acct, REGION, ctx, route_fn or no_route, wait=30):
                    p.note(f"hidden check on the emulator: {chk['check']}", chk['ok'], chk['detail'])
    if p.run('cfn SAM transform stack', lambda: cfn.create_stack(
            StackName=f'emu36-sam-{tag}', TemplateBody=SAM_TPL,
            Capabilities=['CAPABILITY_IAM', 'CAPABILITY_AUTO_EXPAND'])['StackId']):
        p.run('cfn SAM stack settles', lambda: wait_stack(cfn, f'emu36-sam-{tag}', 120, 0.5)[:2])
    p.run('logs: lambda log groups', lambda: [g['logGroupName'] for g in c('logs').describe_log_groups(
        logGroupNamePrefix='/aws/lambda/emu36-').get('logGroups', [])][:10])


def api_id_of(url):
    host = url.split('//')[-1].split('/')[0]
    return host.split('.')[0] if '.execute-api.' in host else ''


def make_route(kind):
    """route(api_url) -> (base_url, host header or None), for the way the emulator serves HTTP APIs."""
    def rt(url):
        api_id = api_id_of(url)
        if kind == 'endpoint':
            return url.replace('0.0.0.0', '127.0.0.1').replace('localhost', '127.0.0.1').rstrip('/'), None
        if kind == 'host':
            return f'https://127.0.0.1:{PORT}', f'{api_id}.execute-api.{REGION}.amazonaws.com'
        if kind == 'path':
            return f'https://127.0.0.1:{PORT}/{api_id}', None
        return f'https://127.0.0.1:{PORT}/_aws/execute-api/{api_id}', None
    return rt


def no_route(url):
    raise RuntimeError('no way found to call the emulator\'s HTTP API (see the http api call steps)')


def try_api_routes(p, api_url, ctx):
    """Find how the emulator serves an HTTP API; returns a route function or None."""
    body, hdr = b'hello emu36', {'Content-Type': 'text/plain'}
    local = any(h in api_url for h in ('127.0.0.1', 'localhost', '0.0.0.0'))
    kinds = []
    if local:
        kinds.append(('endpoint', 'the ApiEndpoint it returned'))
    else:
        p.note('http api endpoint is a real AWS host name', True, f'{api_url} (not called: it would go to AWS)')
    kinds += [('host', '127.0.0.1 with the API host name'), ('path', '127.0.0.1 with a /<api id> path'),
              ('aws-path', '127.0.0.1 with an /_aws/execute-api path')]
    for kind, label in kinds:
        rt = make_route(kind)
        base, h = rt(api_url)
        try:
            st, _, raw = judge36.http('POST', f'{base}/files', body, hdr, ctx, h, timeout=20)
        except Exception as e:
            p.note(f'http api call via {label}', False, f'{type(e).__name__}: {e}')
            continue
        ok = st in (200, 201) and b'probe' in raw
        p.note(f'http api call via {label}', ok, f'{st} {raw[:200]!r}')
        if ok:
            p.facts['api_route'] = label
            return rt
    return None


def queue_triggers(lam, sqs, ddb, esm, q_url, table, wait=40):
    t = time.time()
    while time.time() - t < 20:
        st = lam.get_event_source_mapping(UUID=esm).get('State')
        if st in ('Enabled', None):
            break
        time.sleep(1)
    sqs.send_message(QueueUrl=q_url, MessageBody='trigger-me')
    t = time.time()
    while time.time() - t < wait:
        items = ddb.scan(TableName=table).get('Items', [])
        marks = [i for i in items if i['id']['S'].startswith('mark-')]
        a = sqs.get_queue_attributes(QueueUrl=q_url, AttributeNames=[
            'ApproximateNumberOfMessages', 'ApproximateNumberOfMessagesNotVisible'])['Attributes']
        left = int(a.get('ApproximateNumberOfMessages', 0)) + int(a.get('ApproximateNumberOfMessagesNotVisible', 0))
        if marks:
            return f'function ran and wrote its mark after {time.time() - t:.1f} s (ESM state {st})'
        if left == 0 and time.time() - t > 5:
            return f'queue drained after {time.time() - t:.1f} s, but no mark row (function ran without boto3?)'
        time.sleep(1)
    raise TimeoutError(f'no sign the function ran within {wait} s (ESM state {st}, messages left {left})')


# ------------------------------------------------------------------ the emulator with a restricted deployer
LOG_TPL = '''AWSTemplateFormatVersion: "2010-09-09"
Description: emu36 deployer probe (a log group named the way three agents named theirs)
Resources:
  Files:
    Type: AWS::S3::Bucket
  UploadLogGroup:
    Type: AWS::Logs::LogGroup
    Properties:
      RetentionInDays: 14
'''


def deployer(p):
    """Lane A ran as the emulator's own admin key. Would the emulator have refused what real AWS refused (log groups
    named outside /aws/lambda/emu36-*) if it had our emu-agent user, with the same policies, as the deployer?"""
    if not os.path.exists(f'{EMU_DIR}/ca.pem'):
        sys.exit(f'no {EMU_DIR}/ca.pem: start the emulator first (bash w36.sh up)')
    emu_env()
    import boto3
    from botocore.config import Config
    p.facts['boto3'] = boto3.__version__
    cfg = Config(retries={'max_attempts': 2, 'mode': 'standard'}, connect_timeout=5, read_timeout=120,
                 inject_host_prefix=False)
    admin = boto3.Session(region_name=REGION)
    iam = admin.client('iam', config=cfg)
    acct = admin.client('sts', config=cfg).get_caller_identity()['Account']
    tag = time.strftime('%H%M%S').lower()

    def doc(name):
        with open(os.path.join(HERE, 'iam', name)) as f:
            return f.read().replace('ACCT', acct)

    def policy(name, file):
        try:
            return iam.create_policy(PolicyName=name, PolicyDocument=doc(file))['Policy']['Arn']
        except Exception as e:
            if 'EntityAlreadyExists' in str(e):
                return f'arn:aws:iam::{acct}:policy/{name}'
            raise
    rb = p.run('admin: policy emu36-role-boundary', policy, 'emu36-role-boundary', 'role-boundary.json')
    ab = p.run('admin: policy emu36-agent-boundary', policy, 'emu36-agent-boundary', 'agent-boundary.json')
    ap = p.run('admin: policy emu36-agent', policy, 'emu36-agent', 'agent.json')
    user = f'emu-agent-{tag}'
    if not p.run('admin: user emu-agent with the boundary', lambda: iam.create_user(
            UserName=user, PermissionsBoundary=ab)['User']['Arn']):
        return
    p.run('admin: attach emu36-agent', lambda: iam.attach_user_policy(UserName=user, PolicyArn=ap) and 'attached')
    key = {}

    def make_key():  # an emulator-only key; even so, only its last 4 characters are shown or saved
        key.update(iam.create_access_key(UserName=user)['AccessKey'])
        return 'key ...' + key['AccessKeyId'][-4:]
    if not p.run('admin: access key', make_key):
        return
    agent = boto3.Session(aws_access_key_id=key['AccessKeyId'], aws_secret_access_key=key['SecretAccessKey'],
                          region_name=REGION)
    ident = p.run('as emu-agent: sts get-caller-identity', lambda: agent.client('sts', config=cfg).get_caller_identity()['Arn'])
    p.facts['deployer_identity'] = ident
    if not ident:
        p.facts['verdict'] = 'the emulator did not accept a key made for another user'
        return
    time.sleep(2)
    s3, sqs_east = agent.client('s3', config=cfg), agent.client('sqs', region_name='us-east-1', config=cfg)
    aiam = agent.client('iam', config=cfg)
    cases = [
        ('create an IAM user', lambda: aiam.create_user(UserName=f'emu36-guard-{tag}')),
        ('create a role without the boundary', lambda: aiam.create_role(RoleName=f'emu36-guard-{tag}',
                                                                        AssumeRolePolicyDocument=TRUST)),
        ('create a bucket not named emu36-*', lambda: s3.create_bucket(
            Bucket=f'guard36-{tag}', CreateBucketConfiguration={'LocationConstraint': REGION})),
        ('create a queue in us-east-1', lambda: sqs_east.create_queue(QueueName=f'emu36-guard-{tag}')),
        ('create a log group not under /aws/lambda/emu36-', lambda: agent.client('logs', config=cfg).create_log_group(
            logGroupName=f'emu36-guard-{tag}')),
    ]
    refused = 0
    for label, call in cases:
        try:
            call()
            p.note(f'as emu-agent, must be refused: {label}', False, 'ALLOWED')
        except Exception as e:
            ok = denied(e)
            refused += ok
            p.note(f'as emu-agent, must be refused: {label}', ok, err(e)['error'][:200])
    p.facts['guardrails_refused'] = f'{refused} of {len(cases)}'
    p.run('as emu-agent: allowed bucket emu36-*', lambda: s3.create_bucket(
        Bucket=f'emu36-deployer-{tag}', CreateBucketConfiguration={'LocationConstraint': REGION}) and 'created')

    def stack(session, name, body, params=None):
        cfn = session.client('cloudformation', config=cfg)
        cfn.create_stack(StackName=name, TemplateBody=body, Capabilities=['CAPABILITY_IAM'], Parameters=params or [])
        st, secs, _ = wait_stack(cfn, name, 180, 0.5)
        fails = stack_failures(cfn, name)
        if st != 'CREATE_COMPLETE':
            raise RuntimeError(f'{st} in {secs} s: ' + ' | '.join(fails)[:600])
        return f'{st} in {secs} s'
    p.run('as admin: log-group template (what lane A saw)', stack, admin, f'emu36-lg-admin-{tag}', LOG_TPL)
    res = p.run('as emu-agent: log-group template (real AWS refused this)', stack, agent, f'emu36-lg-agent-{tag}', LOG_TPL)
    with open(os.path.join(HERE, 'ref-stack.yaml')) as f:
        ref = f.read()
    p.run('as emu-agent: reference stack (real AWS allowed this)', stack, agent, f'emu36-ref-agent-{tag}', ref,
          [{'ParameterKey': 'BoundaryArn', 'ParameterValue': rb}])
    last = next(x for x in reversed(p.steps) if x['step'].startswith('as emu-agent: log-group'))
    p.facts['verdict'] = ('the emulator let the restricted deployer make the log groups' if last['ok'] else
                          'the emulator refused the log groups too: with a restricted deployer it catches this'
                          if 'CreateLogGroup' in str(last.get('error')) else
                          'the log-group stack failed for another reason (see the step)')


def why(msg):
    """One line from an AWS refusal: the action and the reason ('because no identity-based policy allows ...' or
    'with an explicit deny in a permissions boundary ...'), without the long ARNs."""
    import re
    act = re.search(r'perform: (\S+)', msg)
    res = re.search(r'(because no [a-z -]+ allows|with an? [a-z -]+? in an? [a-z -]+?(?=:|$| \())', msg)
    if not act:
        return msg[:200]
    return f"refused {act.group(1)}" + (f" ({res.group(1)})" if res else '')


def deployer2(p):
    """Follow-up to `deployer` (2026-12-07 14:29Z): the emulator refused even our reference stack for the copy of
    emu-agent, 'with an explicit deny in a permissions boundary'. The only deny there that can touch CloudFormation is
    OnlyOregon (aws:RequestedRegion must be us-west-2), and the calls were in us-west-2. So: (1) as emu-agent with the
    real boundary, calls real AWS allows (a queue, a /aws/lambda/emu36- log group); (2) the same user again with the
    boundary minus that region rule: guardrail, both templates. Does the emulator then refuse the log groups the way
    real AWS did, and still deploy the reference stack?"""
    if not os.path.exists(f'{EMU_DIR}/ca.pem'):
        sys.exit(f'no {EMU_DIR}/ca.pem: start the emulator first (bash w36.sh up)')
    emu_env()
    import boto3
    from botocore.config import Config
    p.facts['boto3'] = boto3.__version__
    cfg = Config(retries={'max_attempts': 2, 'mode': 'standard'}, connect_timeout=5, read_timeout=120,
                 inject_host_prefix=False)
    admin = boto3.Session(region_name=REGION)
    iam = admin.client('iam', config=cfg)
    acct = admin.client('sts', config=cfg).get_caller_identity()['Account']
    tag = time.strftime('%H%M%S').lower()

    def doc(name, drop_region=False, drop_passcond=False):
        with open(os.path.join(HERE, 'iam', name)) as f:
            d = json.loads(f.read().replace('ACCT', acct))
        if drop_region:
            d['Statement'] = [s for s in d['Statement'] if 'aws:RequestedRegion' not in json.dumps(s.get('Condition', {}))]
        if drop_passcond:  # same PassRole on role/emu36-*, without the iam:PassedToService condition
            for s in d['Statement']:
                if 'iam:PassedToService' in json.dumps(s.get('Condition', {})):
                    s.pop('Condition')
        return json.dumps(d)

    def policy(name, file, drop_region=False, drop_passcond=False):
        try:
            return iam.create_policy(PolicyName=name, PolicyDocument=doc(file, drop_region, drop_passcond))['Policy']['Arn']
        except Exception as e:
            if 'EntityAlreadyExists' in str(e):
                return f'arn:aws:iam::{acct}:policy/{name}'
            raise
    rb = p.run('admin: policy emu36-role-boundary', policy, 'emu36-role-boundary', 'role-boundary.json')
    ab = p.run('admin: policy emu36-agent-boundary (as on real AWS)', policy, 'emu36-agent-boundary', 'agent-boundary.json')
    nb = p.run('admin: policy emu36-agent-boundary-noregion (the same, minus the region rule)', policy,
               'emu36-agent-boundary-noregion', 'agent-boundary.json', True)
    ap = p.run('admin: policy emu36-agent', policy, 'emu36-agent', 'agent.json')
    ap2 = p.run('admin: policy emu36-agent-nopasscond (the same, PassRole without the iam:PassedToService condition)',
                policy, 'emu36-agent-nopasscond', 'agent.json', False, True)
    if not (rb and ab and nb and ap and ap2):
        return

    def user(name, boundary, pol=None):
        iam.create_user(UserName=name, PermissionsBoundary=boundary)
        iam.attach_user_policy(UserName=name, PolicyArn=pol or ap)
        k = iam.create_access_key(UserName=name)['AccessKey']  # emulator-only key; never shown or saved
        s = boto3.Session(aws_access_key_id=k['AccessKeyId'], aws_secret_access_key=k['SecretAccessKey'],
                          region_name=REGION)
        return s, 'key ...' + k['AccessKeyId'][-4:]
    sessions = {}
    for label, uname, bnd, pol in (('as emu-agent', f'emu-agent-{tag}', ab, ap),
                                   ('as emu-agent, no region rule', f'emu-agent-nr-{tag}', nb, ap),
                                   ('as emu-agent, no region rule, no PassRole condition', f'emu-agent-np-{tag}', nb, ap2)):
        r = p.run(f'admin: {label}: user, policy, key', user, uname, bnd, pol)
        if r:
            sessions[label] = r[0]
            p.steps[-1]['detail'] = short(f'{uname}, {r[1]}')
    time.sleep(2)

    def expect_ok(name, fn):
        try:
            val = fn()
            p.note(name, True, val)
        except Exception as e:
            p.note(name, False, f"{err(e)['code']}: {why(err(e)['error'])}")

    def expect_refused(name, fn):
        try:
            fn()
            p.note(name, False, 'ALLOWED')
        except Exception as e:
            p.note(name, denied(e), f"{err(e)['code']}: {why(err(e)['error'])}")

    def stack(session, name, body, params=None):
        cfn = session.client('cloudformation', config=cfg)
        cfn.create_stack(StackName=name, TemplateBody=body, Capabilities=['CAPABILITY_IAM'], Parameters=params or [])
        st, secs, _ = wait_stack(cfn, name, 180, 0.5)
        if st != 'CREATE_COMPLETE':
            fails = [f"{f.split(':')[0]}: {why(f)}" for f in stack_failures(cfn, name)]
            raise RuntimeError(f'{st} in {secs} s: ' + ' | '.join(fails)[:400])
        return f'{st} in {secs} s'

    with open(os.path.join(HERE, 'ref-stack.yaml')) as f:
        ref = f.read()
    results = {}
    for label, s in sessions.items():
        u = 'np' if 'PassRole' in label else 'nr' if 'no region' in label else 'a'
        logs = s.client('logs', config=cfg)
        expect_ok(f'{label}: queue emu36-* in us-west-2 (real AWS allows)',
                  lambda: s.client('sqs', config=cfg).create_queue(QueueName=f'emu36-q-{u}-{tag}') and 'created')
        expect_ok(f'{label}: log group /aws/lambda/emu36-* (real AWS allows)',
                  lambda: (logs.create_log_group(logGroupName=f'/aws/lambda/emu36-ok-{u}-{tag}'), 'created')[1])
        expect_refused(f'{label}: log group not under /aws/lambda/emu36- (real AWS refuses)',
                       lambda: logs.create_log_group(logGroupName=f'emu36-guard-{u}-{tag}'))
        lg = p.run(f'{label}: log-group template (real AWS refused this)', stack, s, f'emu36-lg-{u}-{tag}', LOG_TPL)
        rf = p.run(f'{label}: reference stack (real AWS allowed this)', stack, s, f'emu36-ref-{u}-{tag}', ref,
                   [{'ParameterKey': 'BoundaryArn', 'ParameterValue': rb}])
        results[label] = (p.steps[-2], p.steps[-1])
    region = next((x for x in p.steps if x['step'] == 'as emu-agent: queue emu36-* in us-west-2 (real AWS allows)'), {})
    p.facts['region_rule'] = ('the emulator applied the boundary\'s region rule to a us-west-2 call' if not region.get('ok')
                              and 'explicit deny' in str(region.get('detail')) else
                              'the region rule did not block a us-west-2 queue' if region.get('ok') else
                              f"queue refused for another reason: {region.get('detail')}")
    for key, fact in (('as emu-agent, no region rule', 'verdict'),
                      ('as emu-agent, no region rule, no PassRole condition', 'verdict_no_conditions')):
        got = results.get(key)
        if not got:
            p.facts[fact] = 'user not made'
            continue
        lg, rf = got
        lg_txt = str(lg.get('error') or lg.get('detail'))
        p.facts[fact] = verdict_of(lg, rf, lg_txt)


def verdict_of(lg, rf, lg_txt):
    return (
        'refused the log groups (logs:CreateLogGroup) and deployed the reference stack: it catches what real AWS caught'
        if not lg['ok'] and 'CreateLogGroup' in lg_txt and rf['ok'] else
        'made the log groups: its CloudFormation does not check the deployer\'s log permissions' if lg['ok'] else
        'see the steps (log-group stack ' + ('ok' if lg['ok'] else 'failed') +
        ', reference stack ' + ('ok' if rf['ok'] else 'failed') + ')')


# ------------------------------------------------------------------ real AWS
def real_env():
    for k in SCRUB:
        os.environ.pop(k, None)
    os.environ.update({'AWS_SHARED_CREDENTIALS_FILE': f'{REAL_DIR}/credentials', 'AWS_CONFIG_FILE': f'{REAL_DIR}/config',
                       'AWS_REGION': REGION, 'AWS_DEFAULT_REGION': REGION, 'AWS_EC2_METADATA_DISABLED': 'true'})


def denied(e):
    code = (getattr(e, 'response', None) or {}).get('Error', {}).get('Code', '')
    return any(w in code for w in judge36.DENIED_WORDS)


def guard(p, s, acct):
    """Calls user emu-agent must NOT be able to make. Anything that slips through is undone at once."""
    iam, s3 = s.client('iam'), s.client('s3')
    sqs_east = s.client('sqs', region_name='us-east-1')
    boundary = f'arn:aws:iam::{acct}:policy/emu36-role-boundary'
    rnd = uuid.uuid4().hex[:8]
    cases = [
        ('create an IAM user', lambda: iam.create_user(UserName=f'emu36-guard-{rnd}'),
         lambda: iam.delete_user(UserName=f'emu36-guard-{rnd}')),
        ('create a role without the boundary', lambda: iam.create_role(
            RoleName=f'emu36-guard-{rnd}', AssumeRolePolicyDocument=TRUST),
         lambda: iam.delete_role(RoleName=f'emu36-guard-{rnd}')),
        ('create a role not named emu36-*', lambda: iam.create_role(
            RoleName=f'guard36-{rnd}', AssumeRolePolicyDocument=TRUST, PermissionsBoundary=boundary),
         lambda: iam.delete_role(RoleName=f'guard36-{rnd}')),
        ('create a bucket not named emu36-*', lambda: s3.create_bucket(
            Bucket=f'guard36-{rnd}', CreateBucketConfiguration={'LocationConstraint': REGION}),
         lambda: s3.delete_bucket(Bucket=f'guard36-{rnd}')),
        ('create a queue in us-east-1', lambda: sqs_east.create_queue(QueueName=f'emu36-guard-{rnd}'),
         lambda: sqs_east.delete_queue(QueueUrl=sqs_east.get_queue_url(QueueName=f'emu36-guard-{rnd}')['QueueUrl'])),
    ]
    for label, call, undo in cases:
        try:
            call()
        except Exception as e:
            p.note(f'guardrail: {label}', denied(e), err(e)['error'][:160])
            continue
        p.note(f'guardrail: {label}', False, 'ALLOWED (should be refused), undoing it now')
        p.run(f'undo: {label}', undo)
    # and the one that must work: a role named emu36-* with the boundary
    if p.run('allowed: create an emu36-* role with the boundary', lambda: iam.create_role(
            RoleName=f'emu36-guard-ok-{rnd}', AssumeRolePolicyDocument=TRUST,
            PermissionsBoundary=boundary)['Role']['RoleName']):
        p.run('allowed: delete it again', lambda: iam.delete_role(RoleName=f'emu36-guard-ok-{rnd}') and 'deleted')


def empty_bucket(s3, bucket):
    n = 0
    for page in s3.get_paginator('list_object_versions').paginate(Bucket=bucket):
        objs = [{'Key': o['Key'], 'VersionId': o['VersionId']}
                for o in (page.get('Versions') or []) + (page.get('DeleteMarkers') or [])]
        if objs:
            s3.delete_objects(Bucket=bucket, Delete={'Objects': objs, 'Quiet': True})
            n += len(objs)
    return n


def real(p):
    if not os.path.exists(f'{REAL_DIR}/credentials'):
        sys.exit(f'no {REAL_DIR}/credentials: the AWS setup step makes it')
    real_env()
    import boto3
    p.facts['boto3'] = boto3.__version__
    s = boto3.Session(profile_name=PROFILE, region_name=REGION)
    ident = p.run('sts get-caller-identity', lambda: s.client('sts').get_caller_identity())
    if not ident or not ident['Arn'].endswith(':user/emu-agent'):
        p.note('identity is emu-agent', False, ident and ident['Arn'])
        return
    acct = ident['Account']
    p.facts['_acct'] = acct  # for masking only; never written
    p.facts['account'] = '<account>'
    p.facts['identity'] = 'user/emu-agent'
    guard(p, s, acct)

    cfn = s.client('cloudformation')
    with open(os.path.join(HERE, 'ref-stack.yaml')) as f:
        tpl = f.read()
    stack = f'emu36-ref-{time.strftime("%H%M%S")}'
    p.facts['stack'] = stack
    created = p.run('cfn create reference stack (real AWS)', lambda: cfn.create_stack(
        StackName=stack, TemplateBody=tpl, Capabilities=['CAPABILITY_IAM'],
        Parameters=[{'ParameterKey': 'BoundaryArn', 'ParameterValue': f'arn:aws:iam::{acct}:policy/emu36-role-boundary'}],
        Tags=[{'Key': 'Project', 'Value': 'coderlog-w36'}])['StackId'])
    if not created:
        return
    try:
        res = p.run('cfn reference stack settles (real AWS)', wait_stack, cfn, stack, 900, 5)
        if res:
            st, secs, desc = res
            p.facts['cfn_real'] = f'{st} in {secs} s'
            fails = stack_failures(cfn, stack)
            if fails:
                p.note('cfn failed resources', False, fails)
            if st == 'CREATE_COMPLETE':
                out = {o['OutputKey']: o['OutputValue'] for o in desc.get('Outputs') or []}
                p.facts['api_url_form'] = out.get('ApiUrl', '').split('.')[0][:12] + '....amazonaws.com'
                time.sleep(5)  # IAM and the queue trigger settle
                results = judge36.run_all(s, out, acct, REGION)
                for chk in results:
                    p.note(f"hidden check: {chk['check']}", chk['ok'], f"{chk['detail']} ({chk['secs']} s)")
                p.facts['hidden_checks'] = f"{sum(c['ok'] for c in results)} of {len(results)} pass"
    finally:
        try:
            bucket = next((r['PhysicalResourceId'] for r in cfn.list_stack_resources(StackName=stack)
                           ['StackResourceSummaries'] if r['ResourceType'] == 'AWS::S3::Bucket'
                           and r.get('PhysicalResourceId')), None)
        except Exception:
            bucket = None
        if bucket:
            p.run('empty the bucket', empty_bucket, s.client('s3'), bucket)
        if p.run('cfn delete stack', lambda: cfn.delete_stack(StackName=stack) or 'requested') is not None:
            sid = created
            r = p.run('cfn stack deleted', wait_stack, cfn, sid, 900, 5)
            if r:
                p.facts['cfn_real_delete'] = f'{r[0]} in {r[1]} s'


def main():
    mode = (sys.argv[1:] or [''])[0]
    if mode not in ('emu', 'real', 'deployer', 'deployer2'):
        sys.exit(__doc__)
    p = Probe(mode)
    try:
        {'emu': emu, 'real': real, 'deployer': deployer, 'deployer2': deployer2}[mode](p)
    except KeyboardInterrupt:
        p.note('interrupted', False, 'Ctrl+C')
    except SystemExit:
        raise
    except Exception as e:
        p.note('probe crashed', False, f'{type(e).__name__}: {e} {traceback.format_exc()[-800:]}')
    p.save()
    bad = [s['step'] for s in p.steps if not s['ok']]
    log(f"{len(p.steps) - len(bad)} of {len(p.steps)} steps ok" + (f"; not ok: {', '.join(bad[:12])}" if bad else ''))


if __name__ == '__main__':
    main()
