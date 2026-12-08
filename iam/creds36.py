#!/usr/bin/env python3
"""creds36.py: credential_process for the agents' profile `real`. Reads emu-agent's key from the credentials file
the AWS setup made (~/.config/coderlog/w36/credentials, profile emu36-agent) and prints it the way the AWS CLI and
SDKs ask for, so the key is never copied into a run folder.

  credential_process = <python> creds36.py <credentials file> <profile>
"""
import configparser, json, os, sys


def main():
    path = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else '~/.config/coderlog/w36/credentials')
    profile = sys.argv[2] if len(sys.argv) > 2 else 'emu36-agent'
    c = configparser.RawConfigParser()
    if not c.read(path) or not c.has_section(profile):
        sys.exit(f'creds36: no profile {profile} in {path}')
    s = c[profile]
    out = {'Version': 1, 'AccessKeyId': s.get('aws_access_key_id', '').strip(),
           'SecretAccessKey': s.get('aws_secret_access_key', '').strip()}
    if s.get('aws_session_token'):
        out['SessionToken'] = s['aws_session_token'].strip()
    if not out['AccessKeyId'] or not out['SecretAccessKey']:
        sys.exit(f'creds36: profile {profile} in {path} has no key')
    print(json.dumps(out))


if __name__ == '__main__':
    main()
