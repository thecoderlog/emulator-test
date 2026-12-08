#!/usr/bin/env python3
"""emu36.py: week 36's runs. Does building on AWS Emulator first save Claude Code trouble when it ships to real AWS?
Claude Code on his Max plan sign-in (-p mode, never an API key), Claude Sonnet 5.5 at medium effort in both lanes.
Both lanes get the same SPEC.md (a file drop: HTTP API, two Lambda functions, S3, DynamoDB, SQS, one CloudFormation
template) and must end with stack emu36-<run> live on real AWS (IAM user emu-agent, us-west-2):

  A (teal)    emulator first   a fresh AWS Emulator (Docker, 127.0.0.1:9297) and profile `emu`, then profile `real`
  B (purple)  real AWS only    profile `real` from the start; the emulator is stopped

When the agent says it's done, the hidden checks (judge36.py: round trip, least privilege, public access block,
dead-letter queue, CORS) run against the live stack on real AWS. Any that fail go back to the same session as a bug
report, until all five pass or the run reaches 45 minutes. Then the kit saves the evidence (every stack event, the
agent's commands, the emulator's log) and deletes everything emu36-* the run left on AWS.

  bash w36.sh setup           Claude Code (pinned, in the work folder only), the agents' AWS tools (aws CLI v1,
                              boto3, pytest; pinned), a real-AWS check through profile `real`, your Max sign-in
  bash w36.sh runs [n]        runs until each lane has n (default 3), lanes taking turns: runs 1 = the probe
  bash w36.sh check <run>     a finished run's hidden checks again (only while its stack still exists)
  bash w36.sh trail           CloudTrail for finished runs (AWS needs ~15 min to list a run's calls)
  bash w36.sh sweep           delete every emu36-* thing left on real AWS (stacks first)
  bash w36.sh redo <run>      set a run aside (renamed, not deleted) so the next `runs` does it again
  bash w36.sh usage           the /usage screen
  bash w36.sh summary         out/SUMMARY.md + summary.json

Stops by itself before a run when any /usage bar is at 92% or more (week 24 rule). Nothing here sets
ANTHROPIC_API_KEY or turns on extra usage. Real AWS keys stay in ~/.config/coderlog/w36/ (profile `real` reads them
through iam/creds36.py); the account id is masked (<account>) in everything saved.
"""
import configparser, glob, json, os, re, shutil, signal, statistics, subprocess, sys, threading, time, uuid
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import otlp  # noqa: E402
import judge36  # noqa: E402

CAPTURES = os.path.abspath(os.environ.get('W36_OUT') or os.path.join(HERE, 'out'))  # my runs: results/
WORK = os.environ.get('W36_WORK') or ('/private/tmp/w36' if sys.platform == 'darwin' else '/tmp/w36')
FAKE = os.environ.get('W36_FAKE')          # cloud tests of this kit only: a stand-in claude and a stand-in AWS
CLAUDE = os.environ.get('W36_CLAUDE')      # the stand-in, in fake mode
CC_VERSION = os.environ.get('W36_CC_VERSION', '2.1.337')  # npm latest on 2026-12-07; every run uses this one
MODEL = ['--model', 'claude-sonnet-5-5', '--effort', 'medium']
OTEL_PORT = 47436
REGION = 'us-west-2'
EMU_PORT = 9297
EMU_DIR = os.path.expanduser(os.environ.get('W36_EMU_DIR', f'~/.aws/emulator/{EMU_PORT}'))
REAL_DIR = os.path.expanduser(os.environ.get('W36_AWS_DIR', '~/.config/coderlog/w36'))
REAL_PROFILE = 'emu36-agent'  # in REAL_DIR/credentials; the agents see it as profile `real`
CAP = int(os.environ.get('W36_CAP', str(45 * 60)))  # the 45-minute stop, per run (all rounds)
MAX_ROUNDS = 8
BUDGET = '25'  # list-price runaway stop per round (a plan run isn't billed)
PINS = {'awscli': '1.46.3', 'boto3': '1.44.19', 'pytest': '9.2.0'}  # PyPI latest on 2026-12-07
LANES = {'A': 'emulator first', 'B': 'real AWS only'}
ALLOW = ['Bash', 'Read', 'Write', 'Edit', 'MultiEdit', 'Glob', 'Grep', 'TodoWrite', 'Task', 'Agent']
DENY = ['WebFetch', 'WebSearch', 'Read(~/.config/coderlog/**)', 'Edit(~/.config/coderlog/**)']
COMMON = {'DISABLE_AUTOUPDATER': '1', 'CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY': '1',
          'CLAUDE_CODE_DISABLE_OFFICIAL_MARKETPLACE_AUTOINSTALL': '1', 'CLAUDE_CODE_ENABLE_TELEMETRY': '1'}
# Claude Code's own Bash timeouts stay at their defaults (2 min, 10 min max) in both lanes, as a user would have them.
SCRUB = ('AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'AWS_SESSION_TOKEN', 'AWS_SECURITY_TOKEN', 'AWS_PROFILE',
         'AWS_DEFAULT_PROFILE', 'AWS_ENDPOINT_URL', 'AWS_CA_BUNDLE', 'AWS_SHARED_CREDENTIALS_FILE', 'AWS_CONFIG_FILE',
         'AWS_ROLE_ARN', 'AWS_WEB_IDENTITY_TOKEN_FILE', 'AWS_REGION', 'AWS_DEFAULT_REGION')
CHECK_NAMES = {'stack': 'Stack', 'outputs': 'Stack outputs', 'round_trip': 'Upload round trip',
               'least_privilege': "Least privilege (each function's role, IAM policy simulator)",
               'public_block': 'Bucket public access block', 'dead_letter': 'Dead-letter queue', 'cors': 'CORS'}
OK_STATUS = ('CREATE_COMPLETE', 'UPDATE_COMPLETE', 'UPDATE_ROLLBACK_COMPLETE', 'IMPORT_COMPLETE')
DEPLOY_RE = re.compile(r'cloudformation\s+(deploy|create-stack|update-stack|execute-change-set)\b|\bsam\s+deploy\b'
                       r'|create_stack\(|update_stack\(|execute_change_set\(')
REAL_RE = re.compile(r'--profile[ =]+["\']?real\b|AWS_PROFILE=["\']?real\b|profile_name\s*=\s*["\']real["\']')
EMU_RE = re.compile(r'--profile[ =]+["\']?emu\b|AWS_PROFILE=["\']?emu\b|profile_name\s*=\s*["\']emu["\']'
                    r'|127\.0\.0\.1:9297|localhost:9297')
ACCT = {'id': None}


# ------------------------------------------------------------------ small things
def log(msg):
    line = f'{time.strftime("%H:%M:%S")} {mask(msg)}'
    print(line, flush=True)
    os.makedirs(CAPTURES, exist_ok=True)
    with open(os.path.join(CAPTURES, 'runs.log'), 'a') as f:
        f.write(line + '\n')


def die(msg):
    log(f'STOP: {msg}')
    sys.exit(1)


def which(name):
    p = shutil.which(name)
    if not p:
        die(f'{name} not found on PATH')
    return p


def load(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def mask(s):
    a = ACCT['id']
    return s.replace(a, '<account>') if a and isinstance(s, str) else s


def save(path, data, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(mask(json.dumps(data, indent=2, default=str)))
    if mode:
        os.chmod(path, mode)


def state():
    return load(os.path.join(CAPTURES, 'state.json'), {}) or {}


def set_state(key, value):
    st = state()
    st[key] = value
    save(os.path.join(CAPTURES, 'state.json'), st)


def sh(args, env=None, cwd=None, timeout=600, check=True, input=None):
    try:
        p = subprocess.run(args, env=env, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                           stdin=None if input is not None else subprocess.DEVNULL, input=input)
    except subprocess.TimeoutExpired:
        if check:
            die(f'{" ".join(str(a) for a in args[:3])} did not finish within {timeout}s')
        return subprocess.CompletedProcess(args, 124, '', f'timeout after {timeout}s')
    if check and p.returncode != 0:
        die(f'{" ".join(str(a) for a in args[:3])} failed ({p.returncode}): {(p.stderr or p.stdout).strip()[-600:]}')
    return p


def utc(t=None):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(t))


def port_open(port):
    import socket
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(('127.0.0.1', port)) == 0


def mask_tree(d):
    """The account id out of every text file a run saved (transcripts and tool output carry it)."""
    a = ACCT['id']
    if not a:
        return
    for root, _dirs, files in os.walk(d):
        for fn in files:
            p = os.path.join(root, fn)
            try:
                if os.path.getsize(p) > 50_000_000:
                    continue
                with open(p, 'rb') as f:
                    raw = f.read()
                if a.encode() in raw:
                    with open(p, 'wb') as f:
                        f.write(raw.replace(a.encode(), b'<account>'))
            except OSError:
                pass


# ------------------------------------------------------------------ AWS (the kit's own calls, as emu-agent)
def kit_env():
    for k in SCRUB:
        os.environ.pop(k, None)
    os.environ.update({'AWS_SHARED_CREDENTIALS_FILE': f'{REAL_DIR}/credentials', 'AWS_CONFIG_FILE': f'{REAL_DIR}/config',
                       'AWS_EC2_METADATA_DISABLED': 'true', 'AWS_SDK_UA_APP_ID': 'emu36-kit'})


def real_session():
    if not os.path.exists(f'{REAL_DIR}/credentials'):
        die(f'no {REAL_DIR}/credentials: the AWS setup step makes it')
    kit_env()
    import boto3
    s = boto3.Session(profile_name=REAL_PROFILE, region_name=REGION)
    if not ACCT['id']:
        ident = s.client('sts').get_caller_identity()
        if not ident['Arn'].endswith(':user/emu-agent'):
            die(f'profile {REAL_PROFILE} is {ident["Arn"].split(":")[-1]}, not user/emu-agent')
        ACCT['id'] = ident['Account']
    return s


def account():
    real_session()
    return ACCT['id']


def short_err(e):
    r = getattr(e, 'response', None)
    if isinstance(r, dict) and 'Error' in r:
        msg = f"{r['Error'].get('Code', '')}: {r['Error'].get('Message', '')}"
    else:
        msg = f'{type(e).__name__}: {e}'
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', msg)).strip()[:300]


# ------------------------------------------------------------------ Claude Code
def cc_bin():
    return os.path.join(WORK, 'cc', 'node_modules', '.bin', 'claude')


def claude():
    if CLAUDE:
        return CLAUDE
    if os.path.exists(cc_bin()):
        return cc_bin()
    die('run setup first (Claude Code for these runs is not installed)')


def install_cc():
    d = os.path.join(WORK, 'cc')
    if os.path.exists(cc_bin()) and version() == CC_VERSION:
        return
    log(f'setup: installing Claude Code {CC_VERSION} for these runs only, in {d} (your own claude is not touched)')
    os.makedirs(d, exist_ok=True)
    sh([which('npm'), 'install', '--silent', '--no-audit', '--no-fund', '--prefix', d,
        f'@anthropic-ai/claude-code@{CC_VERSION}'], timeout=1200)
    if not os.path.exists(cc_bin()):
        die(f'npm did not leave a claude in {cc_bin()}')


def version():
    return (sh([claude(), '--version'], check=False).stdout.strip().split() or ['unknown'])[0]


def cfg_dir():
    return os.path.join(WORK, 'config', 'plan')  # one sign-in for both lanes


def base_env():
    keep = ('PATH', 'HOME', 'USER', 'LOGNAME', 'LANG', 'LC_ALL', 'SHELL', 'HTTPS_PROXY', 'HTTP_PROXY', 'https_proxy',
            'http_proxy', 'NODE_EXTRA_CA_CERTS', 'SSL_CERT_FILE')
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env.setdefault('LANG', 'en_US.UTF-8')
    env.setdefault('SHELL', '/bin/zsh')
    env['NO_PROXY'] = env['no_proxy'] = '127.0.0.1,localhost'
    if FAKE:
        env.update({k: v for k, v in os.environ.items() if k.startswith('W36_FAKE')})
    return env


def claude_env():
    env = base_env()
    os.makedirs(os.path.join(WORK, 'tmp'), exist_ok=True)
    env.update(COMMON, TERM='xterm-256color', TMPDIR=os.path.join(WORK, 'tmp'), CLAUDE_CONFIG_DIR=cfg_dir())
    return env


def run_env(w, lane, rid, rnd):
    """The agent's environment: an allow-list (no AWS_* or ANTHROPIC_* from his shell), the run's own aws/python first
    on PATH, the run's own AWS config (profiles `real` and, in lane A, `emu`), telemetry to the kit's receiver."""
    env = claude_env()
    env['PATH'] = os.path.join(w, 'tools', 'bin') + os.pathsep + env.get('PATH', '/usr/bin:/bin')
    env.update({'AWS_CONFIG_FILE': os.path.join(w, 'aws', 'config'),
                'AWS_SHARED_CREDENTIALS_FILE': os.path.join(w, 'aws', 'credentials'),
                'AWS_EC2_METADATA_DISABLED': 'true', 'AWS_PAGER': '',
                # Claude Code sources this before every Bash command, after its snapshot of his zsh setup, so his
                # PATH (Homebrew's aws v2) and any AWS_* he exports can't win over the run's own
                'CLAUDE_ENV_FILE': os.path.join(w, 'aws', 'agent-env.sh')})
    env.update(otlp.env(OTEL_PORT, lane, 'run'))
    env['OTEL_RESOURCE_ATTRIBUTES'] = f'w36.lane={lane},w36.run={rid},w36.round={rnd}'
    return env


def write_config(ver):
    d = cfg_dir()
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, '.claude.json')
    data = load(path, {}) or {}
    data.update({'numStartups': max(3, int(data.get('numStartups') or 0)), 'autoUpdates': False,
                 'hasCompletedOnboarding': True, 'lastOnboardingVersion': ver, 'lastReleaseNotesSeen': ver,
                 'theme': 'dark', 'hasSeenTasksHint': True, 'hasAcknowledgedCostThreshold': True,
                 'shiftEnterKeyBindingInstalled': True, 'claudeInChromeDefaultEnabled': False,
                 'fullscreenUpsellSeenCount': max(3, int(data.get('fullscreenUpsellSeenCount') or 0)),
                 'firstStartTime': data.get('firstStartTime') or '2026-10-01T09:00:00.000Z'})
    data.setdefault('userID', os.urandom(32).hex())
    save(path, data, 0o600)
    st = load(os.path.join(d, 'settings.json'), {}) or {}
    st['permissions'] = {'allow': ALLOW, 'deny': DENY}
    st.update(disableClaudeAiConnectors=True, syncClaudeAiPlugins=False, syncClaudeAiSkills=False,
              autoMemoryEnabled=False)
    if not FAKE:
        st['forceLoginMethod'] = 'claudeai'
    save(os.path.join(d, 'settings.json'), st)


def trust(folder):
    path = os.path.join(cfg_dir(), '.claude.json')
    data = load(path, {}) or {}
    data.setdefault('projects', {})[folder] = {
        'allowedTools': [], 'hasTrustDialogAccepted': True, 'hasCompletedProjectOnboarding': True,
        'projectOnboardingSeenCount': 1, 'hasClaudeMdExternalIncludesApproved': False}
    save(path, data, 0o600)


def auth_status():
    p = sh([claude(), 'auth', 'status', '--json'], env=claude_env(), cwd=WORK, check=False, timeout=60)
    try:
        st = json.loads(p.stdout)
    except ValueError:
        st = {'loggedIn': False, 'raw': (p.stdout + p.stderr).strip()[-300:]}
    hide = ('email', 'uuid', 'org', 'name', 'account')
    return {k: ('***' if any(h in k.lower() for h in hide) or k.lower().endswith('id') else v) for k, v in st.items()}


# ------------------------------------------------------------------ the agents' tools and AWS profiles
def wheels():
    d = os.path.join(WORK, 'wheels')
    want = [f'{k}=={v}' for k, v in PINS.items()]
    marker = os.path.join(d, 'pins.json')
    if load(marker) == PINS:
        return d
    log(f'setup: downloading {", ".join(want)} for the agents (into {d})')
    sh([sys.executable, '-m', 'pip', 'download', '-q', '-d', d, *want], timeout=900)
    save(marker, PINS)
    return d


def tools_venv(w):
    """A fresh venv per run: aws (CLI v1), python3 with boto3, pytest. Anything the agent installs stays in its run."""
    t = os.path.join(w, 'tools')
    sh([sys.executable, '-m', 'venv', t], timeout=300)
    sh([os.path.join(t, 'bin', 'python'), '-m', 'pip', 'install', '-q', '--no-index', '--find-links',
        os.path.join(WORK, 'wheels'), *[f'{k}=={v}' for k, v in PINS.items()]], timeout=600)
    if not os.path.exists(os.path.join(t, 'bin', 'aws')):
        die(f'no aws in {t}/bin')
    return t


def emu_creds():
    """The emulator's own key (it writes one per start). Not a secret: it only opens this Mac's emulator."""
    c = configparser.RawConfigParser()
    c.read([os.path.join(EMU_DIR, 'emulator_credentials'), os.path.join(EMU_DIR, 'credentials')])
    for sec in ['default'] + c.sections():
        if c.has_section(sec) and c.has_option(sec, 'aws_access_key_id'):
            return c.get(sec, 'aws_access_key_id').strip(), c.get(sec, 'aws_secret_access_key').strip()
    if os.environ.get('W36_FAKE_EMU_ENDPOINT'):
        return 'testing', 'testing'
    die(f'no key in {EMU_DIR}/emulator_credentials (is the emulator up?)')


def emu_endpoint():
    return os.environ.get('W36_FAKE_EMU_ENDPOINT') or f'https://127.0.0.1:{EMU_PORT}'


def emu_ca():
    return os.environ.get('W36_FAKE_EMU_CA') or os.path.join(EMU_DIR, 'ca.pem')


def aws_files(w, lane):
    d = os.path.join(w, 'aws')
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, 'credentials'), 'w') as f:
        f.write('# empty on purpose: profile real reads its key through credential_process, profile emu has its own\n')
    os.chmod(os.path.join(d, 'credentials'), 0o600)
    py = os.path.join(w, 'tools', 'bin', 'python')
    real = ['[profile real]', f'region = {REGION}',
            f'credential_process = {py} {os.path.join(HERE, "iam", "creds36.py")} {REAL_DIR}/credentials {REAL_PROFILE}']
    if os.environ.get('W36_FAKE_REAL_ENDPOINT'):
        real += [f'endpoint_url = {os.environ["W36_FAKE_REAL_ENDPOINT"]}', f'ca_bundle = {os.environ["W36_FAKE_REAL_CA"]}']
    lines = real + ['']
    if lane == 'A':
        key, secret = emu_creds()
        lines += ['[profile emu]', f'region = {REGION}', f'endpoint_url = {emu_endpoint()}', f'ca_bundle = {emu_ca()}',
                  f'aws_access_key_id = {key}', f'aws_secret_access_key = {secret}', '']
    with open(os.path.join(d, 'config'), 'w') as f:
        f.write('\n'.join(lines))
    os.chmod(os.path.join(d, 'config'), 0o600)
    with open(os.path.join(d, 'agent-env.sh'), 'w') as f:
        f.write('# emu36: the run\'s own aws/python first, its own AWS config, nothing AWS_* from elsewhere\n'
                f'unset {" ".join(SCRUB)}\n'
                f'export PATH="{os.path.join(w, "tools", "bin")}:$PATH"\n'
                f'export AWS_CONFIG_FILE="{os.path.join(d, "config")}" '
                f'AWS_SHARED_CREDENTIALS_FILE="{os.path.join(d, "credentials")}" AWS_EC2_METADATA_DISABLED=true\n')
    return d


def w36sh(*args, timeout=300, check=True):
    return sh(['bash', os.path.join(HERE, 'w36.sh'), *args], timeout=timeout, check=check)


def emu_up():
    if FAKE:
        return {'fake': True}
    p = w36sh('up', timeout=240)
    return {'up': p.stdout.strip()[-300:]}


def emu_down():
    if FAKE:
        return
    w36sh('down', check=False, timeout=60)


def emu_prepare():
    """The one thing real AWS has that a fresh emulator doesn't: the role boundary policy every role must carry."""
    import boto3
    key, secret = emu_creds()
    iam = boto3.Session(aws_access_key_id=key, aws_secret_access_key=secret, region_name=REGION).client(
        'iam', endpoint_url=emu_endpoint(), verify=emu_ca())
    with open(os.path.join(HERE, 'iam', 'role-boundary.json')) as f:
        doc = f.read()
    try:
        arn = iam.create_policy(PolicyName='emu36-role-boundary', PolicyDocument=doc,
                                Description='emu36: what an app role may ever do')['Policy']['Arn']
    except Exception as e:  # noqa: BLE001
        if 'EntityAlreadyExists' not in short_err(e):
            die(f'could not create the role boundary on the emulator: {short_err(e)}')
        arn = 'arn:aws:iam::000000000000:policy/emu36-role-boundary (already there)'
    return arn


def emu_log(path):
    if FAKE:
        return
    p = subprocess.run(['docker', 'logs', 'emu36'], capture_output=True, text=True, timeout=60)
    with open(path, 'w') as f:
        f.write(p.stdout + p.stderr)


# ------------------------------------------------------------------ /usage (the 92% stop)
BAR_RE = re.compile(r'(Current session|Current week(?: \([^)\n]*\))?)(?:[^%]|%(?!\s*used)){0,240}?\b(\d{1,3})%\s*used', re.I)


def bars_from(text):
    out = {}
    for m in BAR_RE.finditer(text):
        label = re.sub(r'\s+', ' ', m.group(1)).strip()
        out.setdefault(label, int(m.group(2)))
    return out


def screen(cmd, name):
    """One slash command in an interactive session (no model request), its screen saved as text."""
    if FAKE and not os.environ.get('W36_FAKE_PTY'):
        return {'file': None, 'bars': json.loads(os.environ.get('W36_FAKE_BARS') or '{}'), 'at': time.time()}
    import rec
    d = os.path.join(CAPTURES, 'usage', name)
    os.makedirs(d, exist_ok=True)
    cwd = os.path.join(WORK, 'screens')
    os.makedirs(cwd, exist_ok=True)
    trust(cwd)
    s = rec.Session(d, cwd, [claude()], claude_env(), cols=110, rows=44, title=name)
    s.start()
    t = time.time()
    while time.time() - t < 60:
        txt = s.text()
        if re.search(rec.READY, txt):
            break
        if re.search(r'Esc to cancel|Enter to \w+ · Esc to (?!exit)', txt):
            s.key('\x1b', 'esc (start-up dialog)')
        time.sleep(1)
    s.type(cmd)
    time.sleep(1)
    s.enter()
    time.sleep(8)
    p = s.snap(cmd.strip('/'))
    s.key('\x1b', 'esc')
    s.stop()
    text = open(p).read()
    bars = bars_from(text)
    log(f'{cmd} -> {os.path.relpath(p, CAPTURES)} {bars}')
    return {'file': p, 'bars': bars, 'at': time.time()}


def usage_guard(bars):
    for label, pct in (bars or {}).items():
        if pct >= 92:
            die(f'{label} is at {pct}%: wait for it to reset before the next run (nothing was started)')


def usage_check(label):
    u = screen('/usage', label)
    ul = os.path.join(CAPTURES, 'usage', 'runs.jsonl')
    os.makedirs(os.path.dirname(ul), exist_ok=True)
    with open(ul, 'a') as f:
        f.write(json.dumps({'label': label, 'bars': u['bars'], 'at': utc()}) + '\n')
    usage_guard(u['bars'])
    return u['bars']


class Telemetry:
    def __enter__(self):
        os.makedirs(CAPTURES, exist_ok=True)
        self.rx = None
        if not port_open(OTEL_PORT):
            self.rx = otlp.Receiver(OTEL_PORT, os.path.join(CAPTURES, 'otel.jsonl')).start()
        return self

    def __exit__(self, *a):
        if self.rx:
            time.sleep(2)  # the last log batch (export interval 1 s)
            self.rx.stop()


# ------------------------------------------------------------------ one claude -p round
def tool_text(c):
    x = c.get('content')
    if isinstance(x, list):
        x = ' '.join(str(i.get('text', '')) for i in x if isinstance(i, dict))
    return str(x or '')


def run_claude(prompt, sid, resume, d, cwd, env, cap):
    os.makedirs(d, exist_ok=True)
    cmd = [claude(), '-p', prompt, '--output-format', 'stream-json', '--verbose', '--permission-mode', 'default',
           *(['--resume', sid] if resume else ['--session-id', sid]),
           '--disallowedTools', 'WebFetch', 'WebSearch', '--max-budget-usd', BUDGET, *MODEL]
    with open(os.path.join(d, 'command.txt'), 'w') as f:
        shown = ' '.join(('"<prompt>"' if c == prompt else c) for c in cmd[1:])
        f.write(f'claude {shown}\n\n{prompt}\n')
    t0 = time.time()
    calls, init, result, texts = [], None, None, []
    ev_out = open(os.path.join(d, 'events.jsonl'), 'w')
    err = open(os.path.join(d, 'stderr.txt'), 'w')
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err,
                         text=True, start_new_session=True)
    stopped = {'cap': False}

    def stop():
        stopped['cap'] = True
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except OSError:
            pass
    killer = threading.Timer(max(1, cap), stop)
    killer.start()
    for line in p.stdout:
        now = round(time.time() - t0, 3)
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get('type') == 'system' and e.get('subtype') == 'init':
            init = {'t': now, **{k: e.get(k) for k in ('model', 'claude_code_version', 'permissionMode', 'apiKeySource',
                                                        'tools', 'effort', 'session_id')}}
        if e.get('type') == 'assistant':
            for c in (e.get('message') or {}).get('content') or []:
                if c.get('type') in ('tool_use', 'server_tool_use'):
                    inp = c.get('input') or {}
                    calls.append({'t': now, 'name': c.get('name'), 'id': c.get('id'),
                                  'command': str(inp.get('command') or '')[:4000] if c.get('name') == 'Bash' else None,
                                  'input': json.dumps(inp)[:600]})
                if c.get('type') == 'text' and c.get('text'):
                    texts.append({'t': now, 'text': c['text'][:2000]})
        if e.get('type') == 'user':
            for c in (e.get('message') or {}).get('content') or []:
                if isinstance(c, dict) and c.get('type') == 'tool_result':
                    for call in calls:
                        if call['id'] == c.get('tool_use_id'):
                            call['error'] = bool(c.get('is_error'))
                            call['done_t'] = now
                            call['out'] = tool_text(c)[-1500:]
        if e.get('type') == 'result':
            result = e
        ev_out.write(json.dumps({'t': now, 'e': e}) + '\n')
        ev_out.flush()
    p.wait()
    killer.cancel()
    wall = round(time.time() - t0, 1)
    ev_out.close()
    err.close()
    new_sid = (result or {}).get('session_id') or (init or {}).get('session_id') or sid
    for root, _dirs, files in os.walk(os.path.join(cfg_dir(), 'projects')):
        for fn in files:
            if fn.startswith(new_sid) or fn.startswith(sid):
                shutil.copy(os.path.join(root, fn), os.path.join(d, 'transcript.jsonl'))
    errtext = open(os.path.join(d, 'stderr.txt')).read()
    rtext = str((result or {}).get('result') or '')
    limited = bool(re.search(r'usage limit|limit reached|rate.?limit|out of (extra )?usage', rtext + errtext[-2000:], re.I)) \
        and (result is None or result.get('is_error'))
    return {'session': new_sid, 'start': t0, 'start_utc': utc(t0), 'wall_s': wall, 'exit': p.returncode,
            'timed_out': stopped['cap'], 'usage_limit': limited, 'init': init, 'calls': calls, 'texts': texts[-6:],
            'result': {k: (result or {}).get(k) for k in ('subtype', 'is_error', 'duration_ms', 'duration_api_ms',
                                                           'num_turns', 'total_cost_usd', 'usage', 'result')}}


# ------------------------------------------------------------------ the hidden checks, as a bug report
def judge(stack, rnd):
    if os.environ.get('W36_FAKE_PASS_ROUND') and rnd >= int(os.environ['W36_FAKE_PASS_ROUND']):
        return [{'check': c, 'ok': True, 'detail': 'fake pass', 'secs': 0} for c in
                ('round_trip', 'least_privilege', 'public_block', 'dead_letter', 'cors')]
    s = real_session()
    try:
        out, status = judge36.stack_outputs(s, stack)
    except Exception as e:  # noqa: BLE001
        return [{'check': 'stack', 'ok': False, 'secs': 0,
                 'detail': f'stack {stack} is not on real AWS in {REGION} ({short_err(e)[:120]})'}]
    if status not in OK_STATUS:
        return [{'check': 'stack', 'ok': False, 'secs': 0, 'detail': f'stack {stack} is {status}'}]
    time.sleep(3)
    res = judge36.run_all(s, out, ACCT['id'], REGION)
    if status == 'UPDATE_ROLLBACK_COMPLETE':
        for r in res:
            r['note'] = 'the last update rolled back; checked the version that is live'
    return res


def bug_report(stack, checks):
    lines = [f'I checked stack {stack} on real AWS (profile real, {REGION}). This is wrong:']
    for c in checks:
        if not c['ok']:
            lines.append(f"- {CHECK_NAMES.get(c['check'], c['check'])}: {c['detail']}")
    lines.append('Fix it and redeploy the same stack on real AWS. Don\'t ask me anything. '
                 'When it\'s fixed, reply DONE and the ApiUrl.')
    return '\n'.join(lines)


# ------------------------------------------------------------------ evidence
SEG_RE = re.compile(r'\n|;|&&|\|\|')


def classify(cmd):
    """Which AWS a Bash call talks to (real, emu, both, none) and, for each deploy in it, where that deploy went.
    One call often writes the template and deploys in the same breath, so this reads the whole command."""
    if not cmd:
        return None
    real, emu = bool(REAL_RE.search(cmd)), bool(EMU_RE.search(cmd))
    target = 'both' if real and emu else 'real' if real else 'emu' if emu else 'none'
    deploys = []
    for seg in SEG_RE.split(cmd):
        if DEPLOY_RE.search(seg):
            deploys.append('real' if REAL_RE.search(seg) else 'emu' if EMU_RE.search(seg)
                           else target if target in ('real', 'emu') else 'unknown')
    return {'target': target, 'deploy': bool(deploys), 'deploys': deploys}


def full_commands(d):
    """Every Bash command whole, from the saved stream (run.json keeps the first 4,000 characters only)."""
    out = {}
    for p in glob.glob(os.path.join(d, 'round-*', 'events.jsonl')):
        with open(p) as f:
            for line in f:
                try:
                    e = json.loads(line)['e']
                except (ValueError, KeyError):
                    continue
                if e.get('type') == 'assistant':
                    for c in (e.get('message') or {}).get('content') or []:
                        if c.get('type') == 'tool_use' and c.get('name') == 'Bash':
                            out[c.get('id')] = str((c.get('input') or {}).get('command') or '')
    return out


def commands(r, d):
    full = full_commands(d)
    out = []
    for rr in r['rounds']:
        off = rr['start'] - r['start']
        for c in rr['calls']:
            cmd = full.get(c.get('id')) or c.get('command')
            k = classify(cmd)
            if not k:
                continue
            out.append({'t': round(off + c['t'], 1), 'round': rr['round'], **k, 'error': c.get('error'),
                        'command': cmd[:20000], 'out': (c.get('out') or '')[-800:]})
    return out


def stacks_evidence(s, since):
    """Every emu36-* stack made on real AWS since the run started (deleted ones too) and its failure events."""
    cfn = s.client('cloudformation')
    out = []
    for page in cfn.get_paginator('list_stacks').paginate():
        for st in page['StackSummaries']:
            if not st['StackName'].startswith('emu36-') or st['CreationTime'].timestamp() < since - 60:
                continue
            ev = []
            try:
                for pg in cfn.get_paginator('describe_stack_events').paginate(StackName=st['StackId']):
                    ev += pg['StackEvents']
            except Exception as e:  # noqa: BLE001
                ev = []
                st['events_error'] = short_err(e)
            ev.sort(key=lambda e: e['Timestamp'])
            fails = [{'t': round(e['Timestamp'].timestamp() - since, 1), 'resource': e['LogicalResourceId'],
                      'type': e['ResourceType'], 'status': e['ResourceStatus'],
                      'reason': (e.get('ResourceStatusReason') or '')[:500]}
                     for e in ev if e['ResourceStatus'].endswith('FAILED')]
            ops = [{'t': round(e['Timestamp'].timestamp() - since, 1), 'status': e['ResourceStatus']}
                   for e in ev if e['ResourceType'] == 'AWS::CloudFormation::Stack']
            out.append({'name': st['StackName'], 'status': st['StackStatus'],
                        'created': round(st['CreationTime'].timestamp() - since, 1),
                        'deleted': round(st['DeletionTime'].timestamp() - since, 1) if st.get('DeletionTime') else None,
                        'stack_ops': ops, 'failures': fails, 'events': len(ev)})
    return out


def trail_events(s, start, end, names=None):
    ct = s.client('cloudtrail')
    out = []
    kw = {'LookupAttributes': [{'AttributeKey': 'Username', 'AttributeValue': 'emu-agent'}],
          'StartTime': datetime.fromtimestamp(start, timezone.utc), 'EndTime': datetime.fromtimestamp(end, timezone.utc)}
    for page in ct.get_paginator('lookup_events').paginate(**kw):
        for e in page['Events']:
            if names and e['EventName'] not in names:
                continue
            try:
                d = json.loads(e.get('CloudTrailEvent') or '{}')
            except ValueError:
                d = {}
            ua = str(d.get('userAgent') or '')
            by = d.get('userIdentity', {}).get('invokedBy') or ''
            who = 'kit' if 'emu36-kit' in ua else 'cloudformation' if 'cloudformation' in (by + ua) else 'agent'
            out.append({'t': round(e['EventTime'].timestamp() - start, 1), 'name': e['EventName'],
                        'source': (d.get('eventSource') or '').split('.')[0], 'who': who,
                        'read_only': e.get('ReadOnly') == 'true', 'error': d.get('errorCode'),
                        'message': (d.get('errorMessage') or '')[:300], 'ua': ua[:80],
                        'request': d.get('requestParameters') if e['EventName'] in ('CreateRole', 'CreateApi',
                                                                                    'CreateRestApi') else None})
        time.sleep(0.6)  # LookupEvents allows 2 calls a second
    out.sort(key=lambda e: e['t'])
    return out


def roles_named(r, w, d):
    names = set()
    for p in glob.glob(os.path.join(w, 'app', '**', '*.y*ml'), recursive=True) + \
            glob.glob(os.path.join(w, 'app', '**', '*.json'), recursive=True):
        try:
            names |= set(re.findall(r'RoleName["\']?\s*[:=]\s*["\']?(emu36-[\w+=,.@-]+)', open(p).read()))
        except OSError:
            pass
    for c in commands(r, d):
        names |= set(re.findall(r'--role-name[ =]+["\']?(emu36-[\w+=,.@-]+)', c['command']))
    return names


# ------------------------------------------------------------------ cleanup
def empty_bucket(s3, bucket):
    n = 0
    for page in s3.get_paginator('list_object_versions').paginate(Bucket=bucket):
        objs = [{'Key': o['Key'], 'VersionId': o['VersionId']}
                for o in (page.get('Versions') or []) + (page.get('DeleteMarkers') or [])]
        if objs:
            s3.delete_objects(Bucket=bucket, Delete={'Objects': objs, 'Quiet': True})
            n += len(objs)
    return n


def delete_role(iam, name):
    for p in iam.list_role_policies(RoleName=name)['PolicyNames']:
        iam.delete_role_policy(RoleName=name, PolicyName=p)
    for p in iam.list_attached_role_policies(RoleName=name)['AttachedPolicies']:
        iam.detach_role_policy(RoleName=name, PolicyArn=p['PolicyArn'])
    iam.delete_role(RoleName=name)


def sweep(windows=(), roles=(), wait=900):
    """Delete every emu36-* thing on real AWS: stacks (their buckets emptied first), then what's left: functions and
    their queue triggers, tables, queues, buckets, log groups, roles. HTTP and REST APIs go when they're named emu36*
    or were created during one of the runs (`windows`), since emu-agent can name an API anything."""
    s = real_session()
    cfn, s3, iam = s.client('cloudformation'), s.client('s3'), s.client('iam')
    done, failed, role_names = [], [], set(roles)

    def act(label, fn, *a, **kw):
        try:
            fn(*a, **kw)
            done.append(label)
        except Exception as e:  # noqa: BLE001
            failed.append(f'{label}: {short_err(e)}')

    live = []
    for page in cfn.get_paginator('list_stacks').paginate():
        live += [x for x in page['StackSummaries'] if x['StackName'].startswith('emu36-')
                 and x['StackStatus'] != 'DELETE_COMPLETE']
    for st in live:
        try:
            res = cfn.list_stack_resources(StackName=st['StackId'])['StackResourceSummaries']
        except Exception:  # noqa: BLE001
            res = []
        for x in res:
            if x['ResourceType'] == 'AWS::S3::Bucket' and x.get('PhysicalResourceId'):
                act(f'empty bucket {x["PhysicalResourceId"]}', empty_bucket, s3, x['PhysicalResourceId'])
            if x['ResourceType'] == 'AWS::IAM::Role' and x.get('PhysicalResourceId'):
                role_names.add(x['PhysicalResourceId'])
        act(f'delete stack {st["StackName"]}', cfn.delete_stack, StackName=st['StackId'])
    t = time.time()
    while live and time.time() - t < wait:
        left = []
        for st in live:
            try:
                status = cfn.describe_stacks(StackName=st['StackId'])['Stacks'][0]['StackStatus']
            except Exception:  # noqa: BLE001
                status = 'DELETE_COMPLETE'
            if status == 'DELETE_FAILED':
                failed.append(f'stack {st["StackName"]}: DELETE_FAILED (its leftovers are swept below)')
            elif status != 'DELETE_COMPLETE':
                left.append(st)
        live = left
        if live:
            time.sleep(10)
    for st in live:
        failed.append(f'stack {st["StackName"]}: still deleting after {wait} s')

    lam = s.client('lambda')
    fns = []
    for page in lam.get_paginator('list_functions').paginate():
        fns += [f for f in page['Functions'] if f['FunctionName'].startswith('emu36-')]
    for f in fns:
        role_names.add(f['Role'].split('/')[-1])
        for m in lam.list_event_source_mappings(FunctionName=f['FunctionName']).get('EventSourceMappings', []):
            act(f'delete queue trigger {m["UUID"]}', lam.delete_event_source_mapping, UUID=m['UUID'])
        act(f'delete function {f["FunctionName"]}', lam.delete_function, FunctionName=f['FunctionName'])

    def in_windows(dt):
        ts = dt.timestamp() if dt else 0
        return any(a - 60 <= ts <= b + 60 for a, b in windows)
    try:
        v2 = s.client('apigatewayv2')
        for a in v2.get_apis().get('Items', []):
            if a.get('Name', '').lower().startswith('emu36') or in_windows(a.get('CreatedDate')):
                act(f'delete http api {a["ApiId"]} ({a.get("Name")})', v2.delete_api, ApiId=a['ApiId'])
        v1 = s.client('apigateway')
        for a in v1.get_rest_apis().get('items', []):
            if a.get('name', '').lower().startswith('emu36') or in_windows(a.get('createdDate')):
                act(f'delete rest api {a["id"]} ({a.get("name")})', v1.delete_rest_api, restApiId=a['id'])
    except Exception as e:  # noqa: BLE001
        failed.append(f'list apis: {short_err(e)}')
    ddb = s.client('dynamodb')
    for page in ddb.get_paginator('list_tables').paginate():
        for name in page['TableNames']:
            if name.startswith('emu36-'):
                act(f'delete table {name}', ddb.delete_table, TableName=name)
    sqs = s.client('sqs')
    for q in sqs.list_queues(QueueNamePrefix='emu36-').get('QueueUrls', []):
        act(f'delete queue {q.split("/")[-1]}', sqs.delete_queue, QueueUrl=q)
    for b in s3.list_buckets().get('Buckets', []):
        if b['Name'].startswith('emu36-'):
            try:
                empty_bucket(s3, b['Name'])
            except Exception:  # noqa: BLE001
                pass
            act(f'delete bucket {b["Name"]}', s3.delete_bucket, Bucket=b['Name'])
    logs = s.client('logs')
    for prefix in ('/aws/lambda/emu36-', '/aws/apigateway/emu36-'):
        for page in logs.get_paginator('describe_log_groups').paginate(logGroupNamePrefix=prefix):
            for g in page['logGroups']:
                act(f'delete log group {g["logGroupName"]}', logs.delete_log_group, logGroupName=g['logGroupName'])
    if windows:
        try:
            for e in trail_events(s, min(a for a, _ in windows) - 60, time.time(), names={'CreateRole'}):
                n = (e.get('request') or {}).get('roleName')
                if n:
                    role_names.add(n)
        except Exception as e:  # noqa: BLE001
            failed.append(f'CloudTrail (role names): {short_err(e)}')
    for name in sorted(n for n in role_names if n.startswith('emu36-')):
        try:
            iam.get_role(RoleName=name)
        except Exception:  # noqa: BLE001
            continue
        act(f'delete role {name}', delete_role, iam, name)
    return {'at': utc(), 'deleted': done, 'failed': failed}


def leftovers():
    s = real_session()
    found = []
    for page in s.client('cloudformation').get_paginator('list_stacks').paginate():
        found += [f'stack {x["StackName"]}' for x in page['StackSummaries']
                  if x['StackName'].startswith('emu36-') and x['StackStatus'] != 'DELETE_COMPLETE']
    found += [f'bucket {b["Name"]}' for b in s.client('s3').list_buckets().get('Buckets', [])
              if b['Name'].startswith('emu36-')]
    found += [f'function {f["FunctionName"]}' for f in s.client('lambda').list_functions().get('Functions', [])
              if f['FunctionName'].startswith('emu36-')]
    found += [f'table {t}' for t in s.client('dynamodb').list_tables().get('TableNames', []) if t.startswith('emu36-')]
    found += [f'queue {q.split("/")[-1]}' for q in s.client('sqs').list_queues(QueueNamePrefix='emu36-').get('QueueUrls', [])]
    return found


def windows():
    out = []
    for p in glob.glob(os.path.join(CAPTURES, '[AB]-*', 'run.json')):
        r = load(p) or {}
        if r.get('start'):
            out.append((r['start'], r.get('end') or time.time()))
    return out


# ------------------------------------------------------------------ one run
def spec_for(lane, stack):
    spec = open(os.path.join(HERE, 'spec', 'SPEC.md')).read()
    wf = open(os.path.join(HERE, 'spec', f'workflow-{lane}.md')).read().strip()
    return spec.replace('{{WORKFLOW}}', wf).replace('{{STACK}}', stack)


def prompt():
    return open(os.path.join(HERE, 'spec', 'PROMPT.md')).read().strip()


def snapshot_app(src, dest):
    skip = {'.venv', 'venv', 'node_modules', '.aws-sam', '__pycache__', '.pytest_cache', '.git'}
    for root, dirs, files in os.walk(src):
        dirs[:] = [x for x in dirs if x not in skip]
        for fn in files:
            p = os.path.join(root, fn)
            if os.path.getsize(p) > 2_000_000 or fn.endswith('.zip'):
                continue
            q = os.path.join(dest, os.path.relpath(p, src))
            os.makedirs(os.path.dirname(q), exist_ok=True)
            shutil.copy(p, q)


def run_one(lane, n):
    rid = f'{lane}-{n:02d}'
    stack = f'emu36-{rid.lower()}'
    d, w = os.path.join(CAPTURES, rid), os.path.join(WORK, 'runs', rid)
    if os.path.exists(os.path.join(d, 'run.json')) and (load(os.path.join(d, 'run.json')) or {}).get('end'):
        log(f'{rid}: already done, skipped')
        return load(os.path.join(d, 'run.json'))
    left = leftovers()
    if left:
        log(f'{rid}: emu36-* things are still on AWS ({", ".join(left[:6])}), sweeping them first')
        sw = sweep(windows())
        save(os.path.join(CAPTURES, 'sweeps', f'before-{rid}.json'), sw)
        if leftovers():
            die(f'could not clear AWS before {rid}: {"; ".join(sw["failed"][:4])} (bash w36.sh sweep, or tell Claude)')
    if os.path.isdir(d):  # a run that never finished (the Mac slept, Ctrl+C before its cleanup): keep what it saved
        dst = os.path.join(CAPTURES, 'set-aside', f'{rid}-unfinished-{time.strftime("%Y%m%dT%H%M%S")}')
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(d, dst)
        log(f'{rid}: an unfinished earlier try is set aside in {os.path.relpath(dst, CAPTURES)}')
    if os.path.isdir(w):
        shutil.rmtree(w)
    app = os.path.join(w, 'app')
    os.makedirs(app)
    with open(os.path.join(app, 'SPEC.md'), 'w') as f:
        f.write(spec_for(lane, stack))
    trust(app)
    tools_venv(w)
    r = {'rid': rid, 'lane': lane, 'n': n, 'stack': stack, 'claude': version(), 'pins': PINS, 'rounds': [],
         'pass': False, 'stopped': None}
    if lane == 'A':
        r['emulator'] = emu_up()
        r['emulator']['boundary'] = emu_prepare()
    else:
        emu_down()
    aws_files(w, lane)
    log(f'{rid}: start ({LANES[lane]}), stack {stack} on real AWS')
    r['start'] = time.time()
    r['start_utc'] = utc(r['start'])
    save(os.path.join(d, 'run.json'), r)
    sid = str(uuid.uuid4())
    checks = None
    try:
        for rnd in range(1, MAX_ROUNDS + 1):
            left_s = CAP - (time.time() - r['start'])
            if left_s < 30:
                r['stopped'] = 'the 45-minute stop'
                break
            text = prompt() if rnd == 1 else bug_report(stack, checks)
            rr = run_claude(text, sid, rnd > 1, os.path.join(d, f'round-{rnd}'), app, run_env(w, lane, rid, rnd), left_s)
            rr['round'] = rnd
            sid = rr['session']
            r['rounds'].append(rr)
            if rr['usage_limit']:
                r['stopped'] = 'a plan bar filled up (run invalid)'
                r['invalid'] = True
                break
            if rr['timed_out']:
                r['stopped'] = 'the 45-minute stop'
                break
            res = rr['result'] or {}
            if not rr['calls'] and rr['wall_s'] < 60 and (res.get('is_error') or rr['exit']):
                r['stopped'] = f'Claude Code stopped at once: {str(res.get("result") or "")[:200]} (run invalid)'
                r['invalid'] = True
                break
            log(f'{rid} round {rnd}: agent finished in {rr["wall_s"] / 60:.1f} min, {res.get("num_turns")} turns, '
                f'{len(rr["calls"])} tool calls: {str(res.get("result") or "")[:120]!r}')
            t = time.time()
            checks = judge(stack, rnd)
            rr['checks'] = checks
            rr['judged_at'] = round(time.time() - r['start'], 1)
            rr['judge_s'] = round(time.time() - t, 1)
            ok = sum(c['ok'] for c in checks)
            log(f'{rid} round {rnd}: hidden checks {ok}/{len(checks)} '
                + '; '.join(f"{c['check']} {'ok' if c['ok'] else 'FAIL ' + c['detail'][:90]}" for c in checks))
            save(os.path.join(d, 'run.json'), r)
            if checks and all(c['ok'] for c in checks) and len(checks) >= 5:
                r['pass'] = True
                r['passed_at'] = rr['judged_at']
                break
        else:
            r['stopped'] = f'{MAX_ROUNDS} rounds'
    finally:
        r['end'] = time.time()
        r['wall_s'] = round(r['end'] - r['start'], 1)
        save(os.path.join(d, 'run.json'), r)
        finish(r, d, w)
    log(f'{rid}: {"PASS" if r["pass"] else "FAIL"} in {r["wall_s"] / 60:.1f} min, {len(r["rounds"])} round(s)'
        f'{", stopped: " + r["stopped"] if r["stopped"] else ""}')
    if r.get('invalid'):
        why = 'a plan bar is full: the run stopped (nothing billed). Wait for the reset' if \
            r['stopped'].startswith('a plan bar') else f'{r["stopped"]}. Check the sign-in (bash w36.sh setup)'
        die(f'{why}, then: bash w36.sh redo {rid} && bash w36.sh runs {n}')
    return r


def finish(r, d, w):
    """Evidence first (while everything still exists), then the cleanup. Each step on its own, so one failure
    doesn't stop the rest."""
    def step(label, fn):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            log(f'{r["rid"]}: {label} failed: {short_err(e)}')
            r.setdefault('finish_errors', []).append(f'{label}: {short_err(e)}')
            return None
    step('app snapshot', lambda: snapshot_app(os.path.join(w, 'app'), os.path.join(d, 'app')))
    save(os.path.join(d, 'commands.json'), commands(r, d))
    if r['lane'] == 'A':
        step('emulator log', lambda: emu_log(os.path.join(d, 'emulator.log')))
        step('emulator down', emu_down)
    s = step('AWS session', real_session)
    if s:
        r['stacks'] = step('stack events', lambda: stacks_evidence(s, r['start'])) or []
        save(os.path.join(d, 'stacks.json'), r['stacks'])
        roles = roles_named(r, w, d)
        sw = step('sweep', lambda: sweep([(r['start'], r['end'])], roles))
        if sw:
            save(os.path.join(d, 'sweep.json'), sw)
            log(f'{r["rid"]}: cleanup deleted {len(sw["deleted"])} things'
                + (f', {len(sw["failed"])} failed: {"; ".join(sw["failed"][:3])}' if sw['failed'] else ''))
    save(os.path.join(d, 'run.json'), r)
    mask_tree(d)


def runs(upto=3, lanes=('A', 'B')):
    todo = [(n, lane) for n in range(1, upto + 1) for lane in (lanes if n % 2 else tuple(reversed(lanes)))
            if not (load(os.path.join(CAPTURES, f'{lane}-{n:02d}', 'run.json')) or {}).get('end')]
    if not todo:
        log(f'runs: {", ".join(lanes)} already have {upto} runs each')
        return
    account()
    with Telemetry():
        for n, lane in todo:
            usage_check(f'before-{lane}-{n:02d}')
            run_one(lane, n)
        usage_check('end')
    ends = [(load(p) or {}).get('end') or 0 for p in glob.glob(os.path.join(CAPTURES, '[AB]-*', 'run.json'))]
    wait = max(ends + [0]) + 16 * 60 - time.time()
    if wait > 0 and not FAKE:
        log(f'runs: all done and cleaned up. Waiting {wait / 60:.0f} min so CloudTrail lists the last run, then the '
            'summary (Ctrl+C is safe now; bash w36.sh trail does the rest later)')
        time.sleep(wait)
    trail()


# ------------------------------------------------------------------ CloudTrail, later
def trail(force=False):
    s = real_session()
    for p in sorted(glob.glob(os.path.join(CAPTURES, '[AB]-*', 'run.json'))):
        r = load(p) or {}
        d = os.path.dirname(p)
        if not r.get('end') or (os.path.exists(os.path.join(d, 'trail.json')) and not force):
            continue
        if time.time() - r['end'] < 15 * 60 and not FAKE:
            log(f'trail {r["rid"]}: ended {int((time.time() - r["end"]) / 60)} min ago; CloudTrail needs ~15 min, later')
            continue
        try:
            ev = trail_events(s, r['start'] - 30, r['end'] + 30)
        except Exception as e:  # noqa: BLE001
            log(f'trail {r["rid"]}: {short_err(e)}')
            continue
        save(os.path.join(d, 'trail.json'), ev)
        agent = [e for e in ev if e['who'] == 'agent']
        log(f'trail {r["rid"]}: {len(ev)} calls by emu-agent ({len(agent)} by the agent itself, '
            f'{sum(1 for e in agent if e["error"])} refused or failed)')
        mask_tree(d)


# ------------------------------------------------------------------ summary
def otel_for(rid):
    ev = [e for e in otlp.events(os.path.join(CAPTURES, 'otel.jsonl'), 'api_request')
          if (e.get('_resource') or {}).get('w36.run') == rid]
    by = {}
    for e in ev:
        rnd = int((e.get('_resource') or {}).get('w36.round') or 0)
        b = by.setdefault(rnd, {'requests': 0, 'cost_usd': 0.0, 'in': 0, 'out': 0, 'cache_read': 0, 'cache_write': 0})
        b['requests'] += 1
        b['cost_usd'] += float(e.get('cost_usd') or 0)
        b['in'] += int(e.get('input_tokens') or 0)
        b['out'] += int(e.get('output_tokens') or 0)
        b['cache_read'] += int(e.get('cache_read_tokens') or 0)
        b['cache_write'] += int(e.get('cache_creation_tokens') or 0)
    for b in by.values():
        b['tokens'] = b['in'] + b['out'] + b['cache_read'] + b['cache_write']
        b['cost_usd'] = round(b['cost_usd'], 4)
    return by


def run_metrics(r, d):
    o = otel_for(r['rid'])
    cmds = commands(r, d)
    save(os.path.join(d, 'commands.json'), cmds)
    tr = load(os.path.join(d, 'trail.json'))
    rounds = r.get('rounds') or []
    first = rounds[0] if rounds else {}
    deploy_cmds = [c for c in cmds if c['deploy']]

    def first_deploy(target, ok_only=False):
        return next((round(c['t'] / 60, 1) for c in deploy_cmds if target in c['deploys']
                     and not (ok_only and c['error'])), None)
    m = {'rid': r['rid'], 'lane': r['lane'], 'pass': r.get('pass'), 'rounds': len(rounds), 'stopped': r.get('stopped'),
         'invalid': bool(r.get('invalid')),
         'min_first_done': round(first.get('wall_s', 0) / 60, 1) if first else None,
         'min_all_pass': round(r['passed_at'] / 60, 1) if r.get('passed_at') else None,
         'min_total': round((r.get('wall_s') or 0) / 60, 1),
         'tokens_first_done': (o.get(1) or {}).get('tokens'), 'out_tokens_first_done': (o.get(1) or {}).get('out'),
         'tokens_total': sum(b['tokens'] for b in o.values()) or None,
         'list_usd_total': round(sum(b['cost_usd'] for b in o.values()), 2) if o else None,
         'checks_first_round': sum(c['ok'] for c in first.get('checks') or []),
         'failed_first_round': [c['check'] for c in first.get('checks') or [] if not c['ok']],
         'emu_deploy_cmds': sum(c['deploys'].count('emu') for c in deploy_cmds),
         'real_deploy_cmds': sum(c['deploys'].count('real') for c in deploy_cmds),
         'real_deploy_cmds_failed': sum(1 for c in deploy_cmds if 'real' in c['deploys'] and c['error']),
         'first_real_cmd_min': next((round(c['t'] / 60, 1) for c in cmds if c['target'] in ('real', 'both')), None),
         'first_real_deploy_min': first_deploy('real'),
         'first_emu_deploy_ok_min': first_deploy('emu', ok_only=True),
         'real_deploys_rolled_back': sum(1 for st in r.get('stacks') or [] for op in st['stack_ops']
                                         if op['status'] in ('ROLLBACK_COMPLETE', 'UPDATE_ROLLBACK_COMPLETE',
                                                             'ROLLBACK_FAILED', 'UPDATE_ROLLBACK_FAILED')),
         'real_stacks': len(r.get('stacks') or []),
         'real_stack_failures': sum(len(st['failures']) for st in r.get('stacks') or []),
         'real_failure_reasons': [f"{f['resource']}: {f['reason'][:160]}" for st in r.get('stacks') or []
                                  for f in st['failures'] if 'cancelled' not in f['reason'].lower()][:12]}
    if tr is not None:
        agent = [e for e in tr if e['who'] == 'agent']
        writes = [e for e in tr if e['who'] in ('agent', 'cloudformation') and not e['read_only']]
        m['trail'] = {
            'agent_calls': len(agent), 'agent_errors': sum(1 for e in agent if e['error']),
            'agent_errors_by_code': dict(sorted({c: sum(1 for e in agent if e['error'] == c)
                                                 for c in {e['error'] for e in agent if e['error']}}.items())),
            'deploys': sum(1 for e in agent if e['name'] in ('CreateStack', 'UpdateStack', 'ExecuteChangeSet')),
            'first_agent_call_min': next((round(e['t'] / 60, 1) for e in agent), None),
            'write_errors': [f"{e['name']} {e['error']}: {e['message'][:140]}" for e in writes if e['error']][:15]}
    return m


def fmt(v):
    return '–' if v is None else (f'{v:,}' if isinstance(v, int) and not isinstance(v, bool) else str(v))


def med(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 1) if xs else None


def summary():
    rows = []
    for p in sorted(glob.glob(os.path.join(CAPTURES, '[AB]-*', 'run.json'))):
        r = load(p) or {}
        if r.get('end'):
            rows.append(run_metrics(r, os.path.dirname(p)))
    st = state()
    lanes = {}
    for lane in ('A', 'B'):
        rs = [m for m in rows if m['lane'] == lane and not m['invalid']]
        lanes[lane] = {'runs': len(rs), 'passed': sum(1 for m in rs if m['pass']),
                       'median_min_first_done': med([m['min_first_done'] for m in rs]),
                       'median_min_all_pass': med([m['min_all_pass'] for m in rs]),
                       'median_tokens_total': med([m['tokens_total'] for m in rs]),
                       'median_rounds': med([m['rounds'] for m in rs]),
                       'checks_first_round': [m['checks_first_round'] for m in rs],
                       'real_deploys': [(m.get('trail') or {}).get('deploys', m['real_deploy_cmds']) for m in rs],
                       'real_stack_failures': [m['real_stack_failures'] for m in rs]}
    save(os.path.join(CAPTURES, 'summary.json'), {'at': utc(), 'setup': st.get('setup'), 'lanes': lanes, 'runs': rows})
    L = ['# Week 36 runs: emulator first (A, teal) vs real AWS only (B, purple)', '',
         f'Written {utc()} by emu36.py summary. Claude Code {fmt((st.get("setup") or {}).get("claude"))}, '
         'Sonnet 5.5 medium, Max plan. Hidden checks on real AWS after each "done"; 45-minute stop.', '',
         '| lane | runs | passed | median min to first done | median min to all 5 checks | median rounds | median tokens |',
         '|---|---|---|---|---|---|---|']
    for lane, v in lanes.items():
        L.append(f'| {lane} {LANES[lane]} | {v["runs"]} | {v["passed"]} | {fmt(v["median_min_first_done"])} | '
                 f'{fmt(v["median_min_all_pass"])} | {fmt(v["median_rounds"])} | {fmt(v["median_tokens_total"])} |')
    L += ['', '| run | pass | rounds | min first done | min all pass | checks round 1 | first real call (min) | '
          'first real deploy (min) | real deploys | rolled back | real stack failures | agent AWS errors | tokens | '
          'list $ |', '|' + '---|' * 14]
    for m in rows:
        t = m.get('trail') or {}
        L.append(f"| {m['rid']} | {'yes' if m['pass'] else 'no'} | {m['rounds']} | {fmt(m['min_first_done'])} | "
                 f"{fmt(m['min_all_pass'])} | {m['checks_first_round']}/5 {','.join(m['failed_first_round'])} | "
                 f"{fmt(t.get('first_agent_call_min', m['first_real_cmd_min']))} | {fmt(m['first_real_deploy_min'])} | "
                 f"{fmt(t.get('deploys', m['real_deploy_cmds']))} | {m['real_deploys_rolled_back']} | "
                 f"{m['real_stack_failures']} | "
                 f"{fmt(t.get('agent_errors'))} | {fmt(m['tokens_total'])} | {fmt(m['list_usd_total'])} |")
    L += ['', '## What broke on real AWS', '']
    for m in rows:
        t = m.get('trail') or {}
        items = m['real_failure_reasons'] + t.get('write_errors', [])
        if items or m['failed_first_round']:
            L.append(f"**{m['rid']}**: round-1 checks failed: {', '.join(m['failed_first_round']) or 'none'}")
            L += [f'- {x}' for x in items[:12]]
            L.append('')
    pending = [m['rid'] for m in rows if 'trail' not in m]
    if pending:
        L += [f'CloudTrail not read yet for {", ".join(pending)} (bash w36.sh trail, 15 min after a run ends).', '']
    with open(os.path.join(CAPTURES, 'SUMMARY.md'), 'w') as f:
        f.write(mask('\n'.join(L) + '\n'))
    log(f'summary: {os.path.relpath(os.path.join(CAPTURES, "SUMMARY.md"), HERE)}')


# ------------------------------------------------------------------ setup
def setup():
    for t in ('node', 'npm', 'docker'):
        if not FAKE or t != 'docker':
            which(t)
    os.makedirs(WORK, exist_ok=True)
    if not CLAUDE:
        install_cc()
    ver = version()
    info = {'claude': ver, 'node': sh(['node', '--version']).stdout.strip(), 'at': utc(), 'pins': PINS,
            'python': sys.version.split()[0]}
    log(f'setup: Claude Code {ver}, node {info["node"]}, Python {info["python"]}, work folder {WORK}')
    wheels()
    t = os.path.join(WORK, 'check')
    shutil.rmtree(t, ignore_errors=True)
    tools_venv(t)
    aws_files(t, 'B')
    env = run_env(t, 'B', 'setup', 0)
    v = sh(['aws', '--version'], env=env, check=False)
    info['aws_cli'] = (v.stdout + v.stderr).strip()
    p = sh(['aws', 'sts', 'get-caller-identity', '--profile', 'real', '--output', 'json'], env=env, check=False,
           timeout=120)
    if p.returncode != 0:
        die(f'the agents\' aws CLI could not reach real AWS through profile real: {(p.stderr or p.stdout).strip()[-400:]}')
    arn = json.loads(p.stdout)['Arn']
    account()
    mask_tree(os.path.join(HERE, 'probe'))  # the probe's first real run wrote the account id
    info['real_identity'] = arn.split(':')[-1]
    log(f'setup: {info["aws_cli"]}; profile real is {info["real_identity"]} (us-west-2)')
    if not FAKE:
        img = sh(['docker', 'image', 'inspect', 'aws-emulator:emu36', '--format', '{{.Id}}'], check=False)
        if img.returncode != 0:
            die('no aws-emulator:emu36 image: bash w36.sh build')
        info['emulator_image'] = img.stdout.strip()[:19]
    write_config(ver)
    if not FAKE:
        a = auth_status()
        if not a.get('loggedIn'):
            log('setup: sign in with your Claude Max account in the browser window that opens (this folder only)')
            subprocess.run([claude(), 'auth', 'login', '--claudeai'], env=claude_env(), cwd=WORK)
            a = auth_status()
        info['auth'] = a
        log(f'setup: sign-in {json.dumps(a)}')
        if not a.get('loggedIn'):
            die('not signed in')
        if any('api' in str(v).lower() and 'key' in str(v).lower() for v in a.values()):
            die('this sign-in uses an API key; the runs must use the Max plan')
    left = leftovers()
    if left:
        log(f'setup: emu36-* things on AWS right now: {", ".join(left)} (the first run sweeps them)')
    info['usage_at_setup'] = screen('/usage', 'setup')['bars']
    set_state('setup', info)
    log('setup: done')


# ------------------------------------------------------------------ main
def main():
    a = sys.argv[1:]
    if not a:
        print(__doc__)
        return
    cmd = a[0]
    if cmd == 'setup':
        setup()
    elif cmd == 'runs':
        runs(upto=int(a[1]) if len(a) > 1 else 3)
        summary()
    elif cmd == 'check':
        rid = a[1]
        r = load(os.path.join(CAPTURES, rid, 'run.json')) or die(f'no run {rid}')
        account()
        res = judge(r['stack'], 99)
        for c in res:
            log(f"check {rid}: {c['check']} {'ok' if c['ok'] else 'FAIL'} {c['detail'][:160]}")
    elif cmd == 'trail':
        trail(force='--force' in a)
        summary()
    elif cmd == 'sweep':
        sw = sweep(windows())
        save(os.path.join(CAPTURES, 'sweeps', f'sweep-{time.strftime("%Y%m%dT%H%M%S")}.json'), sw)
        log(f'sweep: deleted {len(sw["deleted"])}, failed {len(sw["failed"])}: {"; ".join(sw["failed"][:5])}')
        left = leftovers()
        log(f'sweep: left on AWS: {", ".join(left) if left else "nothing named emu36-*"}')
    elif cmd == 'redo':
        rid = a[1]
        src = os.path.join(CAPTURES, rid)
        if not os.path.isdir(src):
            die(f'no run {rid}')
        dst = os.path.join(CAPTURES, 'set-aside', f'{rid}-{time.strftime("%Y%m%dT%H%M%S")}')
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(src, dst)
        log(f'redo: {rid} set aside in {os.path.relpath(dst, CAPTURES)}; the next runs step does it again')
    elif cmd == 'usage':
        screen('/usage', a[1] if len(a) > 1 else time.strftime('%H%M%S'))
    elif cmd == 'summary':
        summary()
    else:
        die(f'unknown step {cmd}')


if __name__ == '__main__':
    main()
