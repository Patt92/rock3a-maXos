from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");p=r/"src/ravynos/Kernel/Extensions/RavynMacPolicyProbe/RavynMacPolicyProbe.cpp"
s=p.read_text();needle="valid=valid&&thread.snapshot_magic==0xfeedface&&thread.nuser_frames>0;frames=thread.nuser_frames;"
assert needle in s;s=s.replace(needle,needle+r'''
   size_t frame_size=(thread.ss_flags&1)?8:4;
   size_t start=offset+sizeof(thread)+((thread.ss_flags&4)?8:0);
   valid=valid&&thread.nkern_frames==0&&start<=length&&frames<=(length-start)/frame_size&&start+(size_t)frames*frame_size==length;
   if(valid)for(uint32_t i=0;i<frames;i++){uint64_t address=0;memcpy(&address,bytes+start+(size_t)i*frame_size,frame_size);if(address==0||address>=UINT64_C(0x800000000000))valid=false;}
''')
p.write_text(s)
p=r/"tools/prelink-drivers.py";shutil.copy2(p,r/"build/prelink-drivers-before-mac-v80-telemetry.py")
s=p.read_text();old='names += ["_mac_policy_register_v80"]';assert s.count(old)==1;s=s.replace(old,'names += ["_mac_policy_register_v80", "_mac_schedule_telemetry"]');p.write_text(s)
