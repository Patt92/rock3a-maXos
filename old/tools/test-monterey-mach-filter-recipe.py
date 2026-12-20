from pathlib import Path
import json,shutil,hashlib,subprocess,sys
r=Path("/mnt/build/ravynOS");w=r/"build/monterey-mach-filter-recipe-replay";w.mkdir()
files=json.loads((r/"logs/monterey-mach-filter-source.json").read_text())["files"]
for name in files:
 p=w/"src/ravynos/Kernel/xnu"/name;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(r/"build/monterey-mach-filter-before"/name,p)
for name in ["logs","build"]: (w/name).mkdir(exist_ok=True)
(w/"src/apple-xnu-8020.140.41-reference").symlink_to(r/"src/apple-xnu-8020.140.41-reference",target_is_directory=True)
script=(r/"tools/prepare-monterey-mach-filter.py").read_text().replace('r=Path("/mnt/build/ravynOS")','r=Path('+repr(str(w))+')',1)
p=w/"prepare.py";p.write_text(script)
test=subprocess.run([sys.executable,str(p)],capture_output=True,text=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
comparisons=[{"file":n,"matches_tested_source":sha(w/"src/ravynos/Kernel/xnu"/n)==sha(r/"src/ravynos/Kernel/xnu"/n)} for n in files] if test.returncode==0 else []
j={"replay_exit":test.returncode,"stdout":test.stdout,"stderr":test.stderr,"files":comparisons,"all_match":bool(comparisons) and all(v["matches_tested_source"] for v in comparisons)}
(r/"logs/monterey-mach-filter-recipe-replay.json").write_text(json.dumps(j,indent=2)+"\n");print(json.dumps(j,indent=2));assert j["all_match"]