#!/usr/bin/env python3
"""keys-from-csv.py: turn the IAM console's access-key download (emu-agent_accessKeys.csv) into the profile
emu36-agent in ~/.config/coderlog/w36/ (credentials + config, folder 700, files 600), then move the CSV in there too.
Prints no secret: only the last four characters of the key id.

  python3 keys-from-csv.py [path to the csv]      (default ~/Downloads/emu-agent_accessKeys.csv)
"""
import csv, os, shutil, sys

src = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else '~/Downloads/emu-agent_accessKeys.csv')
d = os.path.expanduser('~/.config/coderlog/w36')
os.makedirs(d, mode=0o700, exist_ok=True)
os.chmod(d, 0o700)
with open(src, newline='', encoding='utf-8-sig') as f:
    row = next(csv.DictReader(f))
row = {k.strip().lower(): (v or '').strip() for k, v in row.items() if k}
kid, secret = row.get('access key id', ''), row.get('secret access key', '')
if not kid.startswith('AKIA') or len(secret) < 30:
    sys.exit(f'{src} does not look like an access-key CSV (columns: {", ".join(row)})')


def write(name, text):
    path = os.path.join(d, name)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write(text)
    os.chmod(path, 0o600)


write('credentials', f'[emu36-agent]\naws_access_key_id = {kid}\naws_secret_access_key = {secret}\n')
write('config', '[profile emu36-agent]\nregion = us-west-2\noutput = json\n')
dest = os.path.join(d, os.path.basename(src))
shutil.move(src, dest)
os.chmod(dest, 0o600)
print(f'saved profile emu36-agent (key id ...{kid[-4:]}) in {d}; the CSV moved there too')
