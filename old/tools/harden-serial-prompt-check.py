from pathlib import Path
r=Path('/mnt/build/ravynOS');p=r/'tools/vmware_serial_console.py';s=p.read_text()
old="        stream.write(b'\\r');collect()\n    for command in a.commands:\n"
new="""        stream.write(b'\\r')
        initial=collect()
    if a.prompt.encode() not in initial[-100:]:
        raise TimeoutError("Guest prompt not observed; refusing to send commands")
    for command in a.commands:
"""
assert old in s
(r/'build/vmware_serial_console-before-prompt-check-20261020.py').write_text(s)
p.write_text(s.replace(old,new))
compile(p.read_text(),str(p),'exec')
print('Prompt guard installed; syntax check passes.')
