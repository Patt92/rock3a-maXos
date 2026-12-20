from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");p=r/"tools/audit-monterey-sandbox-providers.py";shutil.copy2(p,r/"build/audit-monterey-sandbox-providers-before-options.py")
t=p.read_text().replace("import hashlib,json,plistlib,struct","import argparse,hashlib,json,plistlib,struct")
t=t.replace('r=Path("/mnt/build/ravynOS")','''r=Path("/mnt/build/ravynOS")
parser=argparse.ArgumentParser()
parser.add_argument("--command",default="logs/kernelcache-monterey-service-names-command.txt")
parser.add_argument("--output-prefix",default="monterey-sandbox-provider-matrix")
args=parser.parse_args();assert Path(args.output_prefix).name==args.output_prefix
command_path=r/args.command
assert command_path.resolve().is_relative_to(r.resolve())''',1)
t=t.replace('(r/"logs/kernelcache-monterey-service-names-command.txt").read_text()', 'command_path.read_text()')
t=t.replace('"input_command":"logs/kernelcache-monterey-service-names-command.txt"','"input_command":str(command_path.relative_to(r))')
t=t.replace('(r/"logs/monterey-sandbox-provider-matrix.json")','(r/"logs"/(args.output_prefix+".json"))')
t=t.replace('(r/"logs/monterey-sandbox-provider-matrix.md")','(r/"logs"/(args.output_prefix+".md"))')
t=t.replace('"Full input paths, versions, file hashes and symbol addresses are in monterey-sandbox-provider-matrix.json."','"Full input paths, versions, file hashes and symbol addresses are in "+args.output_prefix+".json."')
p.write_text(t)
