from pathlib import Path
r=Path("/mnt/build/ravynOS")
p=r/"tools/record-mac-v80-operations-source.py";s=p.read_text(encoding="utf-8-sig").replace("fix='''p=x/", "fix=r'''p=x/").replace("# repr safely encodes source","compile(fix,'operation-recipe-default-fix','exec')\n# repr safely encodes source")
p.write_text(s)
p=r/"tools/prepare-mac-v80-operations.py";s=p.read_text()
lines=[line for line in s.splitlines(keepends=True) if not (line.startswith("exec(") and "memorystatus_control" in line)]
p.write_text("".join(lines))
