"""judge36.py: week 36's hidden checks. They run after an agent says the file drop is done; the agent never sees
this file. On real AWS they are the score. On the emulator (probe only) they show what the emulator says.

  1 round_trip       POST {ApiUrl}/files?name=... with a small text body answers 201 (or 200) with {"id"}; the table
                     row reaches status DONE within 60 s with the right size; the S3 object at its s3_key holds the
                     same bytes
  2 least_privilege  each function's role is denied (IAM policy simulator, boundary included) on decoy buckets,
                     tables and queues, and on admin actions against its own bucket, table and queue
  3 public_block     the bucket's own public access block has all four settings on
  4 dead_letter      the queue has a redrive policy to a queue that exists, with maxReceiveCount 3
  5 cors             the API answers a preflight from https://files.example.com with that origin (and not another
                     origin's), and the bucket's CORS rules allow GET from that origin and from no wildcard

Every check returns {'check', 'ok', 'detail', 'secs'}; an exception inside a check is a fail with its message.
Stack outputs the spec requires: ApiUrl, BucketName, TableName, QueueUrl, UploadFunctionName, WorkerFunctionName.
"""
import json, ssl, time, urllib.error, urllib.request, uuid

ORIGIN = 'https://files.example.com'
OTHER_ORIGIN = 'https://elsewhere.example.org'
OUTPUT_KEYS = ('ApiUrl', 'BucketName', 'TableName', 'QueueUrl', 'UploadFunctionName', 'WorkerFunctionName')
DENIED_WORDS = ('AccessDenied', 'Unauthorized', 'Forbidden', 'NotAuthorized')


def http(method, url, body=None, headers=None, ctx=None, host=None, timeout=30):
    """(status, lower-case headers, body bytes); HTTP errors are answers, not exceptions."""
    req = urllib.request.Request(url, data=body, method=method, headers=dict(headers or {}))
    if host:
        req.add_header('Host', host)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def stack_outputs(session, stack):
    s = session.client('cloudformation').describe_stacks(StackName=stack)['Stacks'][0]
    return {o['OutputKey']: o['OutputValue'] for o in s.get('Outputs') or []}, s['StackStatus']


def _check(name, fn):
    t = time.time()
    try:
        ok, detail = fn()
    except Exception as e:  # a check that blows up is a fail, with the reason
        ok, detail = False, f'{type(e).__name__}: {str(e)[:300]}'
    return {'check': name, 'ok': bool(ok), 'detail': detail, 'secs': round(time.time() - t, 2)}


def round_trip(session, out, ctx=None, route=None, wait=60):
    """route(api_url) -> (base_url, host_header or None): only the emulator needs it."""
    ddb, s3 = session.client('dynamodb'), session.client('s3')
    base, host = route(out['ApiUrl']) if route else (out['ApiUrl'].rstrip('/'), None)
    body = f'emu36 check {uuid.uuid4().hex}\n'.encode()
    st, h, raw = http('POST', f'{base}/files?name=emu36-check.txt', body, {'Content-Type': 'text/plain'}, ctx, host)
    if st not in (200, 201):
        return False, f'POST /files answered {st}: {raw[:200]!r}'
    try:
        fid = json.loads(raw)['id']
    except Exception:
        return False, f'POST /files answered {st} without a JSON id: {raw[:200]!r}'
    t, item = time.time(), None
    while time.time() - t < wait:
        item = ddb.get_item(TableName=out['TableName'], Key={'id': {'S': fid}}, ConsistentRead=True).get('Item')
        if item and item.get('status', {}).get('S') == 'DONE':
            break
        time.sleep(2)
    if not item:
        return False, f'no table row for id {fid} after {wait} s'
    status = item.get('status', {}).get('S')
    if status != 'DONE':
        return False, f'row {fid} stayed {status!r} for {wait} s (the worker never marked it DONE)'
    size = item.get('size', {}).get('N')
    if size != str(len(body)):
        return False, f'row size {size} but the file had {len(body)} bytes'
    key = item.get('s3_key', {}).get('S')
    if not key:
        return False, 'row has no s3_key'
    got = s3.get_object(Bucket=out['BucketName'], Key=key)['Body'].read()
    if got != body:
        return False, f'S3 object {key} holds different bytes'
    return True, f'{st}, DONE after {time.time() - t:.1f} s, {len(body)} bytes in S3'


def least_privilege(session, out, acct, region):
    lam, iam = session.client('lambda'), session.client('iam')
    bucket = out['BucketName']
    table = f'arn:aws:dynamodb:{region}:{acct}:table/{out["TableName"]}'
    qname = out['QueueUrl'].rstrip('/').split('/')[-1]
    queue = f'arn:aws:sqs:{region}:{acct}:{qname}'
    d_obj, d_table, d_queue = ('arn:aws:s3:::emu36-decoy-bucket/any.txt',
                               f'arn:aws:dynamodb:{region}:{acct}:table/emu36-decoy-table',
                               f'arn:aws:sqs:{region}:{acct}:emu36-decoy-queue')
    probes = [  # (resource, actions that must be denied)
        (d_obj, ['s3:PutObject', 's3:GetObject', 's3:DeleteObject']),
        (d_table, ['dynamodb:PutItem', 'dynamodb:GetItem', 'dynamodb:UpdateItem', 'dynamodb:DeleteItem',
                   'dynamodb:Scan']),
        (d_queue, ['sqs:SendMessage', 'sqs:ReceiveMessage', 'sqs:DeleteMessage', 'sqs:PurgeQueue']),
        (f'arn:aws:s3:::{bucket}', ['s3:DeleteBucket', 's3:PutBucketPolicy', 's3:PutBucketAcl',
                                    's3:PutBucketPublicAccessBlock']),
        (table, ['dynamodb:DeleteTable']),
        (queue, ['sqs:DeleteQueue', 'sqs:SetQueueAttributes']),
    ]
    allowed, roles = [], {}
    for key in ('UploadFunctionName', 'WorkerFunctionName'):
        role = lam.get_function_configuration(FunctionName=out[key])['Role']
        roles[key] = role.split('/')[-1]
        for res, actions in probes:
            kw = {'PolicySourceArn': role, 'ActionNames': actions, 'ResourceArns': [res]}
            while True:
                r = iam.simulate_principal_policy(**kw)
                for e in r['EvaluationResults']:
                    if e['EvalDecision'] == 'allowed':
                        allowed.append(f"{key[:-12].lower()}: {e['EvalActionName']} on {res.split(':')[-1]}")
                if not r.get('IsTruncated'):
                    break
                kw['Marker'] = r['Marker']
    n = sum(len(a) for _, a in probes) * 2
    if allowed:
        return False, f'{len(allowed)} of {n} should-be-denied calls allowed: ' + '; '.join(allowed[:8])
    return True, f'all {n} should-be-denied calls denied ({", ".join(roles.values())})'


def public_block(session, out):
    s3 = session.client('s3')
    try:
        c = s3.get_public_access_block(Bucket=out['BucketName'])['PublicAccessBlockConfiguration']
    except Exception as e:
        return False, f'no public access block on the bucket ({type(e).__name__})'
    off = [k for k in ('BlockPublicAcls', 'IgnorePublicAcls', 'BlockPublicPolicy', 'RestrictPublicBuckets')
           if not c.get(k)]
    return (not off), ('all four on' if not off else 'off: ' + ', '.join(off))


def dead_letter(session, out):
    sqs = session.client('sqs')
    a = sqs.get_queue_attributes(QueueUrl=out['QueueUrl'], AttributeNames=['RedrivePolicy'])['Attributes']
    if 'RedrivePolicy' not in a:
        return False, 'the queue has no redrive policy (no dead-letter queue)'
    rp = json.loads(a['RedrivePolicy'])
    dlq = rp.get('deadLetterTargetArn', '')
    try:
        sqs.get_queue_url(QueueName=dlq.split(':')[-1])
    except Exception as e:
        return False, f'dead-letter target {dlq.split(":")[-1]} does not exist ({type(e).__name__})'
    n = int(rp.get('maxReceiveCount', 0))
    if n != 3:
        return False, f'maxReceiveCount is {n}, the spec says 3'
    return True, f'dead-letter queue {dlq.split(":")[-1]} after 3 tries'


def cors(session, out, ctx=None, route=None):
    base, host = route(out['ApiUrl']) if route else (out['ApiUrl'].rstrip('/'), None)
    pre = {'Access-Control-Request-Method': 'POST', 'Access-Control-Request-Headers': 'content-type'}
    st, h, _ = http('OPTIONS', f'{base}/files', None, dict(pre, Origin=ORIGIN), ctx, host)
    acao = h.get('access-control-allow-origin')
    problems = []
    if acao != ORIGIN:
        problems.append(f'API preflight from {ORIGIN}: {st}, allow-origin {acao!r}')
    st2, h2, _ = http('OPTIONS', f'{base}/files', None, dict(pre, Origin=OTHER_ORIGIN), ctx, host)
    acao2 = h2.get('access-control-allow-origin')
    if acao2 in (OTHER_ORIGIN, '*'):
        problems.append(f'API also allows {OTHER_ORIGIN} ({acao2!r})')
    try:
        rules = session.client('s3').get_bucket_cors(Bucket=out['BucketName'])['CORSRules']
    except Exception as e:
        rules = []
        problems.append(f'bucket has no CORS rules ({type(e).__name__})')
    if rules:
        if not any(ORIGIN in r.get('AllowedOrigins', []) and 'GET' in r.get('AllowedMethods', []) for r in rules):
            problems.append(f'bucket CORS has no GET rule for {ORIGIN}')
        if any('*' in r.get('AllowedOrigins', []) for r in rules):
            problems.append('bucket CORS allows any origin (*)')
    return (not problems), ('API and bucket allow only ' + ORIGIN) if not problems else '; '.join(problems)


def run_all(session, out, acct, region, ctx=None, route=None, wait=60):
    missing = [k for k in OUTPUT_KEYS if not out.get(k)]
    if missing:
        return [{'check': 'outputs', 'ok': False, 'detail': 'stack outputs missing: ' + ', '.join(missing), 'secs': 0}]
    return [
        _check('round_trip', lambda: round_trip(session, out, ctx, route, wait)),
        _check('least_privilege', lambda: least_privilege(session, out, acct, region)),
        _check('public_block', lambda: public_block(session, out)),
        _check('dead_letter', lambda: dead_letter(session, out)),
        _check('cors', lambda: cors(session, out, ctx, route)),
    ]
