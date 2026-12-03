#!/usr/bin/python3
"""Credential configuration lifecycle using the common data parser."""
import grp
import json
from pathlib import Path
import re
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
import config as cfg

def main():
    root = Path(__file__).resolve().parents[1]
    local = Path('/etc/server-tools/credentials')
    gid = grp.getgrnam('server-tools').gr_gid
    selected = sys.argv[1:]
    if any(not re.fullmatch(r'[A-Za-z0-9_.-]+\.env', name) for name in selected):
        return 1
    rc = 0
    for template in sorted((root / 'config').glob('*.env.example')):
        name = template.name[:-len('.example')]
        if selected and name not in selected:
            continue
        target = local / name
        try:
            # Reject legacy shell-specific syntax rather than silently changing
            # credential interpretation. No raw values in diagnostics.
            text, _ = cfg.read_secure(target, optional=True, gid=gid, mode=0o640)
            if text is not None:
                for number, key, raw in cfg.assignments(text, target):
                    value = raw.strip()
                    if value.startswith("'"):
                        pass
                    elif any(ch in value for ch in ('$', chr(96), chr(92))):
                        raise cfg.ConfigError('CONFIG_INVALID_SYNTAX', target, number, key,
                                              'Literal value; single quotes for shell metacharacters')
                cfg.parse(text, target)
            print(f'{name}: {cfg.sync(template, target, gid, 0o640)}')
        except cfg.ConfigError as exc:
            print(json.dumps(exc.details('sync_aborted')), file=sys.stderr)
            rc = 1
    return rc

if __name__ == '__main__':
    sys.exit(main())
