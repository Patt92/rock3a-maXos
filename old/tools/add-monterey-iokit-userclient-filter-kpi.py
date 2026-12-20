from pathlib import Path
p=Path('/mnt/build/ravynOS/tools/prelink-drivers.py')
s=p.read_text()
a='parser.add_argument("--monterey-iokit-allocator", action="store_true", help="Expose implemented external typed/data allocation APIs and read-only data ownership diagnostic")\n'
b=a+'parser.add_argument("--monterey-iokit-userclient-filter", action="store_true", help="Expose the implemented IOUserClient filter callback registration KPI")\n'
if s.count(a)!=1: raise SystemExit('argument anchor mismatch')
s=s.replace(a,b,1)
a='''        if info["CFBundleIdentifier"] == "com.apple.kpi.iokit" and options.monterey_iokit_allocator:\n            names += ["_IOMallocData", "_IOFreeData", "_IOMallocTypeImpl", "_IOFreeTypeImpl", "_IOMallocTypeVarImpl", "_IOFreeTypeVarImpl"]\n'''
b=a+'''        if info["CFBundleIdentifier"] == "com.apple.kpi.iokit" and options.monterey_iokit_userclient_filter:\n            names += ["__ZN12IOUserClient23registerFilterCallbacksEPK19io_filter_callbacksm"]\n'''
if s.count(a)!=1: raise SystemExit('KPI anchor mismatch')
s=s.replace(a,b,1)
p.write_text(s)
print('Added exact IOUserClient registration import to prelink KPI interface')
