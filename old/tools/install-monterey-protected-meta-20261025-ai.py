#!/usr/bin/env python3
# Install loginwindow and process-sampling observer through a single-user VM serial shell.
import argparse, base64, ctypes, hashlib, msvcrt, re, time, json, shlex
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('--pipe-name',required=True,help='Windows named-pipe name without the \\\\.\\pipe\\ prefix')
p.add_argument('--log',required=True,type=Path)
p.add_argument('--capture-seconds',type=int,default=260)
p.add_argument('--queue',required=True,type=Path)
a=p.parse_args()
pipe=r'\\.\pipe'+'\\'+a.pipe_name
a.log.parent.mkdir(parents=True,exist_ok=True)
observer=r'''#!/bin/sh
/bin/sleep 50
exec >/dev/console 2>&1
/bin/echo RAVYN_IOSURFACE_SESSION_BEGIN
/usr/sbin/ioreg -r -c IOSurfaceRoot -l
/usr/sbin/ioreg -r -c IOSurfaceRootUserClient -l
/usr/bin/od -An -t u4 /tmp/.CoreDisplayIOFBOpenInfo
ws=$(/bin/launchctl print system/com.apple.WindowServer | /usr/bin/awk '/^[[:space:]]*pid = / {print $3; exit}')
[ -z "$ws" ] || /System/Volumes/Data/cores/stackshot-read "$ws" /System/Volumes/Data/cores/stackshot-WindowServer-l.kcdata
/bin/launchctl kickstart system/com.apple.loginwindow
/bin/echo LOGINWINDOW_KICKSTART_EXIT=$?
/bin/sleep 30
ws=$(/bin/launchctl print system/com.apple.WindowServer | /usr/bin/awk '/^[[:space:]]*pid = / {print $3; exit}')
[ -z "$ws" ] || /System/Volumes/Data/cores/stackshot-read "$ws" /System/Volumes/Data/cores/stackshot-WindowServer-late-l.kcdata
lw=$(/bin/launchctl print system/com.apple.loginwindow | /usr/bin/awk '/^[[:space:]]*pid = / {print $3; exit}')
[ -z "$lw" ] || /System/Volumes/Data/cores/stackshot-read "$lw" /System/Volumes/Data/cores/stackshot-loginwindow-l.kcdata
/bin/launchctl print system/com.apple.WindowServer
/bin/launchctl print system/com.apple.loginwindow
/bin/launchctl print system/com.ravynos.lab.serial-shell
/usr/sbin/ioreg -r -d 1 -c IOResources -l
/bin/echo RAVYN_IOSURFACE_SESSION_END
'''
plist='''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.ravynos.lab.loginwindow-kickstart-test</string>
<key>ProgramArguments</key><array><string>/bin/sh</string><string>/System/Volumes/Data/cores/loginwindow-kickstart-test.sh</string></array>
<key>RunAtLoad</key><true/><key>UserName</key><string>root</string>
<key>StandardOutPath</key><string>/dev/console</string><key>StandardErrorPath</key><string>/dev/console</string>
</dict></plist>
'''
stream=None
for _ in range(600):
 try: stream=open(pipe,'r+b',buffering=0); break
 except OSError: time.sleep(.2)
if stream is None: raise TimeoutError('serial pipe did not appear')
handle=ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
peek=ctypes.windll.kernel32.PeekNamedPipe
peek.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_ulong,ctypes.c_void_p,ctypes.POINTER(ctypes.c_ulong),ctypes.c_void_p]; peek.restype=ctypes.c_int
captured=bytearray(); prompt=re.compile(rb'(?:^|\r?\n)[^\r\n]{0,96}(?:#|%|\$) $')
def read_once(log=None):
 if log is None: log=a.log
 n=ctypes.c_ulong()
 if not peek(handle,None,0,None,ctypes.byref(n),None): raise ctypes.WinError()
 if n.value:
  block=stream.read(min(n.value,65536)); captured.extend(block)
  if log:
   with log.open('ab') as f:f.write(block);f.flush()
  return True
 return False
def drain_prompt(start,timeout):
 end=time.monotonic()+timeout
 while time.monotonic()<end:
  tail=bytes(captured[start:])[-4096:].rstrip(b'\r\n')
  m=prompt.search(tail)
  if m and m.end()==len(tail): return
  read_once(); time.sleep(.02)
 raise TimeoutError(f'root prompt not seen; captured {len(captured)} bytes')
setup_sequence=0
def command(s,timeout=45):
 global setup_sequence
 setup_sequence+=1
 marker='RAVYN_SETUP_ACK_'+str(setup_sequence)
 cmd=s+" ; _rv_status=$?; printf '\\n"+marker+"=%d\\n' \"$_rv_status\""
 stream.write(cmd.encode('ascii')+b'\r')
 print('serial_upload_chunk' if s.startswith("printf '%s'") else 'serial_command='+s[:100],flush=True)
 end=time.monotonic()+timeout
 pattern=re.compile(rb'(?:^|\n)'+marker.encode()+rb'=([0-9]+)\n')
 while time.monotonic()<end:
  read_once()
  match=pattern.search(bytes(captured[-65536:]).replace(b'\r',b''))
  if match:
   status=int(match.group(1))
   if status: print('serial_command_exit='+str(status),flush=True)
   return status
  time.sleep(.02)
 raise TimeoutError('setup acknowledgement missing: '+marker+' command='+s[:100])
# Named pipes exist before EFI reaches the single-user shell. Wait for that
# shell, including a prompt followed by asynchronous kernel logging.
boot_deadline=time.monotonic()+240
if a.log.exists() and b' root# ' in a.log.read_bytes():
 stream.write(b'\x03\r')
else:
 while b' root# ' not in bytes(captured[-65536:]).replace(b'\r',b''):
  if time.monotonic()>boot_deadline: raise TimeoutError('single-user shell did not appear')
  read_once(); time.sleep(.02)
stream.write(b'\x03\r')
command('set +H; echo RAVYN_SETUP_CONNECTED',240)
if command('/sbin/fsck -fy',180):
 if command('/sbin/fsck -fy',180):raise RuntimeError('HFS repair did not converge')
if command('mount -uw /'):raise RuntimeError('root writable mount failed')
command('ls -ld /tmp /private/tmp /System/Volumes/Data/private/tmp'); command('od -An -t u4 /tmp/.CoreDisplayIOFBOpenInfo'); command('if test -f /tmp/.CoreDisplayIOFBOpenInfo; then mv /tmp/.CoreDisplayIOFBOpenInfo /System/Volumes/Data/cores/CoreDisplayIOFBOpenInfo.before-iosurface302-l; fi'); command('test ! -e /tmp/.CoreDisplayIOFBOpenInfo'); command('stty -echo'); command('mkdir -p /System/Volumes/Data/cores /System/Volumes/Data/Library/LaunchDaemons')
commands=['shasum -a 256 /System/Volumes/Data/cores/iosurface-native-probe /System/Volumes/Data/cores/task-identity-native-probe /System/Volumes/Data/cores/codesign-der-probe', '/usr/sbin/sysctl kern.safeboot hw.optional.avx1_0 hw.optional.avx2_0', '/System/Volumes/Data/cores/task-identity-native-probe', '/System/Volumes/Data/cores/iosurface-native-probe > /System/Volumes/Data/cores/iosurface302-probe.out 2>&1 & echo SURFACE_PROBE_PID=$!', '/bin/sleep 2; /bin/cat /System/Volumes/Data/cores/iosurface302-probe.out', '/bin/sync']
commands = ['/usr/sbin/nvram "prev-lang:kbd=en-US:0" && /usr/sbin/nvram "IONVRAM-SYNCNOW-PROPERTY=IONVRAM-SYNCNOW-PROPERTY" && /usr/sbin/nvram prev-lang:kbd', 'if /bin/ps -axo comm | /usr/bin/grep -qx /System/Library/CoreServices/logind; then echo REFUSED_LIVE_LOGIND; exit 1; fi', 'p=/private/var/run/com.apple.logind.didRunThisBoot; test -f "$p" && test ! -L "$p" && test "$(/usr/bin/stat -f %z "$p")" = 0 && /bin/rm "$p" && echo LOGIND_STALE_BOOT_MARKER_REMOVED', '/usr/sbin/ioreg -r -c IOHDIXController -l', '/usr/sbin/sysctl kern.bootargs kern.safeboot hw.optional.avx1_0 hw.optional.avx2_0'] + commands
commands.extend([': > /tmp/exception-protected-ai.b64', "printf '%s' 'H4sIAAAAAAAC/+1cfXBUVxV/u0lIAi0bLFDaQtnWhlJbaRbTQqvRLCR0aSONJKUIxdfN7gv7ms3u+t7b' >> /tmp/exception-protected-ai.b64", "printf '%s' 'AJ12oC6r3dmuzSjU2hFl/BgZxxlRmw5UQ8PHNGCtIlOVltqi0roZUGvVCFSynt95dz/y2KD/OY7vzLx7' >> /tmp/exception-protected-ai.b64", "printf '%s' 'z7kfv3vuueee9/bt3f35+T+OVUuSo0KSJCdddXTtqpKkpOSWQFfR5aNLltu9d7WuaV15r3QROaR/T8A5' >> /tmp/exception-protected-ai.b64", "printf '%s' '7gBOZ+vqzjL93ZYOQq4quSTWw1A2GsVmVrx+l4nXMqUoV5biVkpbSkVZ1o14lz4h3itXm3i7LHKeagTe' >> /tmp/exception-protected-ai.b64", "printf '%s' 'pHF4ckgJxxStDN4j15j95zuKsvOS+gV0Q1Mj6yfQ75uzTbwLzqJcSk6LWWU5HtmgRoKyGumOlsOba+K1' >> /tmp/exception-protected-ai.b64", "printf '%s' 'l8jOf7OuTzNOi7fTKy+9d0VHZ379eIp149czL1eIyyGKZHl91BinZ3m8+SX+UVHSHvafbdFrsSOPU1LR' >> /tmp/exception-protected-ai.b64", "printf '%s' 'YNGrobxeFQU9wn5Z39TbFQ3LMUObEO9kiVyqF+0t6bpx8wr6Db91nkX5pMCrKZErLmF/We7SdWlivKwF' >> /tmp/exception-protected-ai.b64", "printf '%s' 'z+oTjjLrae73tuUr7mltWZ73jWaL3ZrNLFZTxCnFul6StjSIdmhSQ/mDJfUhkn2kyO4l5hJAp1nQl+Qb' >> /tmp/exception-protected-ai.b64", "printf '%s' '4X/LaImpcEqJL1aKyynW+7pL2GV1qyQ1lSmfKlzxMrpujevarWG169bgpnBQ1F8j9PjDoZYfnTE8sR98' >> /tmp/exception-protected-ai.b64", "printf '%s' 't/G53af6uxeKfjxH12S+HAU/8Ts/UGIayfTTLbNE/CkljLtYjGGuw9uVQC3oQlfHJt1QehcsWUB6qV1m' >> /tmp/exception-protected-ai.b64", "printf '%s' 'v3kC/+QS0543CRn2sskmm2yyySabbLLpf5fu86Xe8t7vXeW9z9vZ4XvszGJ60PWlq9bVIZN8qdajJN3P' >> /tmp/exception-protected-ai.b64", "printf '%s' '0mLPaDZFz8cvXIvnwKuIG04eOpfLAWY4uYc4POy2pT/YQM296UclX+JMjS+TPDqWy/ky9/X7Mhk0assk' >> /tmp/exception-protected-ai.b64", "printf '%s' '23PIMnWU7cNDaXt2EaH5EofqUgc9x5JDrm0HfJmmdnqU9WVui9AjbGq/Zyj7Hj0F56q+QU/FyRPxtTxA' >> /tmp/exception-protected-ai.b64", "printf '%s' 'ZjsU2IcH4+x3qTp1MDkUn4WqNNekfrV3Ouq+znUEfcKE/vtUhp4H6FcJeidD+xja8OSqlhC3B6i+9OUr' >> /tmp/exception-protected-ai.b64", "printf '%s' 'oUa61vfhjx91JW+sJeGxQ7DSWu8D3nXeT3nldQeLA/J09uJDg3cPPjJkg2LkxNlKc+iHzaEPTBGzqueh' >> /tmp/exception-protected-ai.b64", "printf '%s' 'X6aPvYn3Ko1JuaoX55rWKwWkUbcIwCusgDeZgFvzgK/UAvCRImC8DGAlA5L9N2cP1FoAj1/OgPfkARMM' >> /tmp/exception-protected-ai.b64", "printf '%s' 'eHMR8IYJAVnDTwvA/Do+buJNy+N9iPFOXAtju5KDZOZsDXcRazZ8kRFvpmpv6sUSHRtNzFcmC8w3a4D5' >> /tmp/exception-protected-ai.b64", "printf '%s' 'OcL0JsZYyc3EC8A3L1LxtRoBmNfx1GWM99U83pOMt4gwWpOjgGsgVgB5ju11FHV70gr1ZRMqnIdqYagz' >> /tmp/exception-protected-ai.b64", "printf '%s' 'cwpQb80xzZd6I4tXYcPJH4utU7Qpds0F7JHtdWPIdrTzHtrxY94/mf6xi83e7l3p7ejInq/mjeQuXYBq' >> /tmp/exception-protected-ai.b64", "printf '%s' 'U6O/1QqNflANjdbM4QXY+p4EqX0O2gweplGzT1A99d26wIGypsNTuPuR2sLUCSPCGDPnIJ1OaWIQe1sy' >> /tmp/exception-protected-ai.b64", "printf '%s' '1nhOnL6qu3uBa+5Wji++3ME0xwbfHQf1Jp6hsaM/vW0HYkD6iR2IAS3prTsQJLKLCDT9LFdlljkSZ53a' >> /tmp/exception-protected-ai.b64", "printf '%s' 'EHpkf00TPD2QHoBpMstyibNjei1XHKKK9G39symd8XlKk8d8maorWN/Lq5G5Wg7TDH4ymXV+fhKyRFMA' >> /tmp/exception-protected-ai.b64", "printf '%s' 'L25c24dGrv0n6cDmx3QvkAqk/TXd3eP1T+333fGSK/EGVUM5yjIrHIlzTu33rMOd0IFBTh/Lzphkmq6y' >> /tmp/exception-protected-ai.b64", "printf '%s' 'ih168Kew599I8IwmTzS7vvYiaZMkh2j1jHqOZZ+s4iV4/CVaS99wcpcIpmleBl9mAAXP49N3dgrhLk8N' >> /tmp/exception-protected-ai.b64", "printf '%s' 'mzXZb1C/5YlcjWvbkC8xyN1c2/e797ue+wvhN9RgobILqVEbrSi2KF5jtKVy2ZVU1pLmqI3gTEX7nA5e' >> /tmp/exception-protected-ai.b64", "printf '%s' 'VrTw7o1dKUkPSdm1VWY09qaGSe+hZtc26P1HWp3UgexrlfDknCv5jhM77KeElR54HWnm5DksZlI6jyxT' >> /tmp/exception-protected-ai.b64", "printf '%s' 'ed4chboeqYblcwN1VJQbqOH0LDXO3miO5H5sEAghcjFX8mUH3AlYDldyiIXDPMXUDx1QfwBDekZpo7cL' >> /tmp/exception-protected-ai.b64", "printf '%s' 'zV6q5hk3V/L2b3cln4HnppMYwvdhtiuZKjEIxRyubWSpxCC0c5oGhFZLaKu4D7h/4nruXQL8kgn45woe' >> /tmp/exception-protected-ai.b64", "printf '%s' '7xTvyNu+jq01PEzrT3pX8np4Rn0wz3Yo8S2zz4+oz8fJPFs/6sDexv5lPzK3ckvqH/vwCseb+zUZFxt0' >> /tmp/exception-protected-ai.b64", "printf '%s' 'KJ1BRe5I4tyY6wuFRQwRWkvqfDZcIaz9Z3YMNM3cha3h+sxv+L6LOAEidwGbPUId0hmwnlc9o7X7hYka' >> /tmp/exception-protected-ai.b64", "printf '%s' 'zcWbU8Ge1p/XajjZPpZ3ujqOMRxccI9GjMHLHtMBoYdnlOKvwHOaeC87RdgaQO/sAmp12ie8FK+IR069' >> /tmp/exception-protected-ai.b64", "printf '%s' 'B9Cmm7D14PJfcXJMMao5ptw6SWwFzxHan1dXIJocmIV0aBZr95W8onveR+kN4FKsfTp5lF0ObpNKPk0l' >> /tmp/exception-protected-ai.b64", "printf '%s' 'if3BVOabmEO66qlq8fiS3EUFw8ndlOKNvumOgxw/p2FuQPQcafUMefdmK9j3Zafp+yWO3zCJ5/pbBzbR' >> /tmp/exception-protected-ai.b64", "printf '%s' 'wO5zQBwSe9W7b6PE+wwFrrl0j2hLjT3PDySPEdIdx40rvalDL7QfpIKHYKzcz+InvHe8Hp+XZoxWTy5x' >> /tmp/exception-protected-ai.b64", "printf '%s' 'crOxKHF2c1uasY2FKDs7xevaNnx6Ht1zagF2gGPxgOiSepNMeZ0TT1vch5T8HoLMiZbUGNUsosZeDpQX' >> /tmp/exception-protected-ai.b64", "printf '%s' 'XJ/rOs/ee6qy6L0qu2bBCZJDxgLyz/4S/8wdTR1InF3M7ony3H4KeMI9Xz1d9TwbM9P0CYS5N7LD4ubV' >> /tmp/exception-protected-ai.b64", "printf '%s' 'khrN3kzYI3/C3j5dCGXZd4l9AW8ms7+TLvnscJsD8TO+qtRHMzvAenI+GukCYyKqsluiyA3LJM7WxG8W' >> /tmp/exception-protected-ai.b64", "printf '%s' '4TbJjl1ZD+dtJLd5YR2QA1BhLbhPgnsAHL5b6u4eF+/xPNzRnvpF6q++1BhCCymXeo2c81G+TdbP5KdP' >> /tmp/exception-protected-ai.b64", "printf '%s' 'uovPncl+UrN23cFc/bwZVFk/n9MPcHoLpws4beB0IaeNnN7O6WJO7+T0I5x+lNNmTpdw2sLpMk59nN7N' >> /tmp/exception-protected-ai.b64", "printf '%s' 'aRunKzht53Qlp52cruJ0NadrOH1gBrx0zjrKvB25+u00rf4QJjzyNq1uCGsz8jo4vAwfOQauEdxhcHi/' >> /tmp/exception-protected-ai.b64", "printf '%s' 'P7IP3Apwz4KDKUe+Aw5fFY3sBIcvBkaeApcA9wS4HeA+A24vuI3gjoGLgHsHXBBcDfxmDbh54PAMELoT' >> /tmp/exception-protected-ai.b64", "printf '%s' '3DJwd4H7CLhV4BaC08DNB7cZ3LXgPg9uOrjvgZsM7ig4Cdy74EbJmUIzEJvOgLsB3O/ANYI7Tpzu71Nk' >> /tmp/exception-protected-ai.b64", "printf '%s' 'XQl3yyF/JBhWNF3yh8PRgN9QZE3xh2UlEoxF1YghacpDSsCQP7SwSzXkQDSo6PmieKQnEt0QkbuUkL9P' >> /tmp/exception-protected-ai.b64", "printf '%s' 'jWr5cjXS5w+rQbk77O+jUjWiG4QtG369R45pUYPaKEHJCNE4QbkMfKGD2aLYJRBW/JqMIUVVtE/RNDWo' >> /tmp/exception-protected-ai.b64", "printf '%s' 'SPoGf8w6QEyNKVJ3VOuRAyE1HJR4Wszmu6soDChqX37OGwNKzFCjEal95b2drUs7W1vk+5evbHWrwab6' >> /tmp/exception-protected-ai.b64", "printf '%s' 'oFtXH1aa6uNu0jGgqTEjqukQC73QJhCNRwyUFoZoqg+H427MDFzwFiSTJS0WWNjYsFiORhTZiPYoEbmI' >> /tmp/exception-protected-ai.b64", "printf '%s' 'KhX6KhFDNTbJtELy7Y0wULc/HjYknmih1uy+XjGEAaKaIUX8BmZlVvljan6eQVGkKUFF6dXliL9Xkcwi' >> /tmp/exception-protected-ai.b64", "printf '%s' 'E69bVXTZHzDieVtJaEJOQm2jcq/SG9VIn0BA0eEGsTAJ5DYbUKv1Uh9dXR+hrJtKu/yBHsm0N6stG4rW' >> /tmp/exception-protected-ai.b64", "printf '%s' 'q5JmtDbKRpUyOQwlCxOJRA1SLK5TfdH+K7ydy1e1ugMhJdCjw8LdfjUc1xTmKSPgpnp9srTMu7yNPiB0' >> /tmp/exception-protected-ai.b64", "printf '%s' 'dJT0XeprXXqPu153x/w6t+/RaGkm579by3+3WZo7xfdLCAy4fnm1Wdcovpe6jFpMN79lctRNAY7D8YvV' >> /tmp/exception-protected-ai.b64", "printf '%s' 'VQ77LYtNNtlkk0022WSTTTbZZJNNNv1/0RPiPPpTIt8p8u+I/FmR7xP5YZEfE/nrIn9b5O+I/LzIK8X5' >> /tmp/exception-protected-ai.b64", "printf '%s' '9KkinyXy60V+i8hvF3mzyO8WeafIPyXykMg1kT8i8s+KvF/kz8z+z36XYJNNNtlkk0022WSTTTbZZJNN' >> /tmp/exception-protected-ai.b64", "printf '%s' '/w807f3SgzhLMK1ZXtGyUtaUQFQLSp/QpP5mGb9l9wdwJKVHXh/3U7koDEbjRgxCrz8QMk9y8PEcKsJP' >> /tmp/exception-protected-ai.b64", "printf '%s' 'ac2fwHepkaBCOOY4OkaQ5a6HFS1KZXrNtPH4OCmB8jqU48QFhFkk+MN+rReCm4RAOKorEOaTEAzrm7im' >> /tmp/exception-protected-ai.b64", "printf '%s' 'gQScnQG/mPgeNcxYzdOEhr36esi+vIxjJ3L+CBFq2sfVBJXSutWWOt3QoptQ8eC4CjWiK5Rp6voQ6x7K' >> /tmp/exception-protected-ai.b64", "printf '%s' '14oDMjAQymP58r5euXAuaIOmmoNtpNoYjiNFNbYryrY4uDDGDR5nQVMjBqP1syiGMDPqHYmh7mnUoQTC' >> /tmp/exception-protected-ai.b64", "printf '%s' 'Tgi6YnTFud8uiLxwOItTOBXEU9HRYHehgV6+wZ5iA5xnKtNiiFvkZ18W5DCaxPWworDGRyFu8KsGmQDy' >> /tmp/exception-protected-ai.b64", "printf '%s' 'cZaFbQQ5ZKlKcsq9IcJTAnFDkUM0ADnadb1+NSLV47hLhdQ/VzTvn9s/E/moQ5Km0rVT/H/DBcg1xd/b' >> /tmp/exception-protected-ai.b64", "printf '%s' 'X0b9ptYWfy8/XchnhAxYl8P8hTfkmSwX/29itlleeOU03yJ7LPJSi7zKIvstcsgiRy1yn0V+1CInLHLK' >> /tmp/exception-protected-ai.b64", "printf '%s' 'In/RIn/bIg9a5KMWOWuRz1nkKY7x8vstssciL7LIH7PInRZ5jUXussiPWOSnLPL3LfLLFvmXFvkNi/yW' >> /tmp/exception-protected-ai.b64", "printf '%s' 'Rcb/PuBELP6/AL/5v1wy/3sABzvhRTjtjCPUV8DX6JpB15WS+b8A+A8GHOW6RvjVHLrwGy/4tFsy//fg' >> /tmp/exception-protected-ai.b64", "printf '%s' 'ethQMo9g10vm/yHgYPJk4Zvz/gs6SFwnl9mbMu/N0jtM4V5w8V2gzH2n5K4j7g7iviDuCOJeYN4FzPhf' >> /tmp/exception-protected-ai.b64", "printf '%s' 'jPzlYn75aF8mzk8U4S+69V0c7CcK8+MDvBnZ8yG9bCw3g3g+ek8ctieO15cI1JeK0PnQXIjJIhhfdJOX' >> /tmp/exception-protected-ai.b64", "printf '%s' '+cgj/twENTSXPjaneRBSkvPHIMk//gVbwJQycEgAAA==' >> /tmp/exception-protected-ai.b64", 'base64 -D /tmp/exception-protected-ai.b64 | /usr/bin/gzip -dc > /cores/exception-protected-native-probe', 'chmod 755 /cores/exception-protected-native-probe', 'shasum -a 256 /cores/exception-protected-native-probe', '/cores/exception-protected-native-probe', '/bin/sync'])
for c in commands:
 if command(c,90):raise RuntimeError("preflight failed: "+c[:100])
stream.write(b'exit\r')
a.log.write_bytes(captured)
end=time.monotonic()+a.capture_seconds
sent=set(); active=None; announced=False
while time.monotonic()<end:
 read_once(a.log)
 if not announced and b'RAVYN_SERIAL_ROOT_READY' in captured:
  announced=True; print('serial_shell_ready',flush=True)
 if active and re.search(rb'\nRAVYN_CMD_END:'+active.encode()+rb' code=([0-9]+)\n',bytes(captured[-65536:]).replace(b'\r',b'')):
  print('command_completed='+active,flush=True); active=None
 if announced and active is None:
  try: queue=json.loads(a.queue.read_text())
  except (OSError,json.JSONDecodeError): queue=[]
  for item in queue:
   key=item['id']
   assert re.fullmatch('[a-zA-Z0-9_-]{1,64}',key)
   if key in sent: continue
   command_text="printf '\nRAVYN_CMD_BEGIN:"+key+"\n'; /bin/sh -c "+shlex.quote(item['command'])+"; _ravyn_rc=$?; printf '\nRAVYN_CMD_END:"+key+" code=%s\n' \"$_ravyn_rc\""
   stream.write(command_text.encode()+b'\r'); sent.add(key); active=key
   print('command_sent='+key,flush=True); break
 time.sleep(.02)
stream.close(); a.log.write_bytes(captured)
text=captured.decode('utf-8','replace').replace('\x00','')
print(f'commands={len(commands)} observer_sha256={hashlib.sha256(observer.encode()).hexdigest()} plist_sha256={hashlib.sha256(plist.encode()).hexdigest()} serial_bytes={len(captured)} log={a.log}')
for line in text.replace('\r','\n').splitlines():
 if any(x in line for x in ('RAVYN_IOSURFACE_SESSION','IOSurfaceRoot','RAVYN_SERIAL_ROOT','STACKSHOT','USERSTACK','THREAD tid','SHAREDCACHE','LOGINWINDOW_KICKSTART_EXIT','RAVYN-ABRT-STACK','RAVYN-EXIT','state =','runs =','pid =','getpwuid','IOFramebufferUserClient','IODisplayConnect','AppleDisplay','loginwindow-kickstart-test.sh')): print(line[:500])
