from pathlib import Path

p = Path('/mnt/build/ravynOS/arm64/tools/drive-installer.py')
lines = p.read_text().splitlines(keepends=True)

new_lines = []
for line in lines:
    if 'def start_vm(session, disk_path, seconds=1200):' in line:
        line = line.replace('seconds=1200', 'seconds=3600')
    elif 'proc = start_vm(SESSION, RAW_DISK, seconds=1200)' in line:
        line = line.replace('seconds=1200', 'seconds=3600')
    elif 'for check in range(20):' in line:
        line = line.replace('range(20)', 'range(90)')
    elif 'timeout=90' in line and 'partition_apfs' in lines[max(0, len(new_lines)-2):len(new_lines)+1][0]:
        line = line.replace('timeout=90', 'timeout=120')
    new_lines.append(line)

p.write_text(''.join(new_lines))
print('Updated drive-installer.py successfully!')
