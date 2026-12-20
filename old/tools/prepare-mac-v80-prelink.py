from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");p=r/"tools/prelink-drivers.py";shutil.copy2(p,r/"build/prelink-drivers-before-mac-v80.py")
t=p.read_text().replace('parser.add_argument("--monterey-proc-ident",','parser.add_argument("--mac-v80-probe", action="store_true", help="Include explicit version80 policy ABI lab driver and implemented registration KPI")\nparser.add_argument("--monterey-proc-ident",',1)
needle='        if names:\n';assert needle in t
t=t.replace(needle,'        if info["CFBundleIdentifier"] == "com.apple.kpi.dsep" and options.mac_v80_probe:\n            names += ["_mac_policy_register_v80"]\n'+needle,1)
needle='if options.apple_acpi:\n    paths.append(root / "build/apple-acpi-reference/IOACPIFamily.kext")'
assert needle in t;t=t.replace(needle,'if options.mac_v80_probe:\n    paths.append(root / "build/obj/RavynMacPolicyProbe/RavynMacPolicyProbe.kext")\n'+needle,1)
p.write_text(t)
