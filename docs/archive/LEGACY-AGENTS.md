# ravynOS workspace instructions

Read all of PLAN.md and the latest NOTES.md entries before work. PLAN.md is the priority and acceptance source of truth. Keep NOTES.md current after material work.

The project is authorized to implement and test macOS userspace on ravynOS under stock VMware. No unlockers or VMware executable patches. VMX edits are allowed. The alternate desktop phase is dead last.

All Linux project work belongs below /mnt/build/ravynOS/. Windows work belongs in C:\Users\Whoever\Documents\ravynOS\. Preserve unrelated repositories and VMs, do not restart WSL or change its global config, and identify exact project PIDs/VM paths before stopping anything. Do not run multiple heavy builds at once.

Read source-repository instructions if present. Keep patches reviewable and downloads/provenance recorded. No publishing or pushing is requested. Distinguish verified runtime behavior from host unit tests or plans. Do not mark the overall goal complete for an ordinary ravynOS shell or a partial milestone.
