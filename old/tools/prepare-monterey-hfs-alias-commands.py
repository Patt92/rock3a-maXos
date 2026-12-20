#!/usr/bin/env python3
"""Prepare explicit, bounded HFS lookup aliases after System/Data verification."""
from pathlib import Path
import json,posixpath,shlex
root=Path('/mnt/build/ravynOS');win=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
audit=json.loads((root/'logs/monterey-firmlink-layout-audit.json').read_text())
paths=[entry['path'] for entry in audit['entries']]
if len(paths)!=17 or len(set(paths))!=17:raise SystemExit('unexpected firmlink path inventory')
q=shlex.quote;preflight=[];create=[];verify=[]
wrap=lambda command:'chroot /Volumes /bin/sh -c '+q('set -eu; '+command)
for path in paths:
    if posixpath.isabs(path) or any(part in ('','..','.') for part in path.split('/')):raise SystemExit('unsafe alias path')
    alias='/Volumes/'+path;physical='/Volumes/System/Volumes/Data/'+path
    relative=posixpath.relpath('System/Volumes/Data/'+path,posixpath.dirname(path) or '.')
    preflight.append(wrap(f'[ -d {q(physical)} ]; [ ! -e {q(alias)} ]; [ ! -L {q(alias)} ]; echo ALIAS_PREFLIGHT_PASS:{q(path)}'))
    create.append(wrap(f'/bin/ln -s {q(relative)} {q(alias)}; echo ALIAS_CREATE_PASS:{q(path)}'))
    verify.append(wrap(f'a=$(/usr/bin/stat -Lf "%d:%i" {q(alias)}); b=$(/usr/bin/stat -Lf "%d:%i" {q(physical)}); [ "$a" = "$b" ]; echo ALIAS_LOOKUP_PASS:{q(path)}'))
# Observe all 17 preflight markers before creating any alias; use bounded serial lines.
report={'scope':'Experimental HFS pathname aliases, not native APFS firmlinks','requires':'Completed System read-back and Data content/metadata verification','paths':paths,'preflight_commands':preflight,'create_commands':create,'verify_commands':verify}
out=root/'logs/monterey-hfs-alias-commands.json';out.write_text(json.dumps(report,indent=2)+'\n')
(win/'logs'/out.name).write_text(out.read_text())
print(json.dumps({'prepared_aliases':len(paths),'output':str(out),'executed':False}))
