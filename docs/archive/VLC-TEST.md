# VLC 3.0.24 on the installed Catalina desktop

Tested2026-10-19 with the preserved source Darwin19.6/RTC profile in stock VMware Workstation Pro. **Application installation/UI pass; video playback FAIL.** This is a compatibility finding, not a supported video-player claim.

## Inputs and native installation

Official Intel64 download: https://download.videolan.org/pub/videolan/vlc/3.0.24/macosx/vlc-3.0.24-intel64.dmg . Publisher SHA256 matched: `1ef6c903e2dc026d4e58ddf7b2a9ed0eb6f8caf80a9a9f46f96490340b962707`. Provenance in logs/vlc-download.json.

Generated silent12second640x36030fpsH264 test clip,360frames. SHA256 `49358261a6623f2ad69ac3d02353da7fc0d5bb42718b02efb61fedfa1bf851ee`. Exact ffmpeg command/payload hashes in logs/vlc-payload.json. This test makes no audio claim.

Separate384MiB FAT32 RAVYNAPPS VMDK was attached after verified native HFS unmount/halt. Actual IOMedia size identified disk2 for this boot; mounted read-only with native mount_msdos. Do not assume that BSD number on another boot.

Native hdiutil attach -readonly -nobrowse mounted the publisher DMG and passed internal CRC verification. Actual Info.plist reports version3.0.24/minimumOS10.7.5. Native ditto installed unchanged /Applications/VLC.app; exit0. codesign --verify --deep --strict returned0 with an empty error log. No re-signing or executable modifications. Native shasum on the copied guest video matches the original.

## Runtime observations

Normal password login succeeded. VLC was launched through the actual UID501 GUI bootstrap. First-run metadata retrieval was declined. The initial open request did not populate the playlist after that dialog, so the file was selected through VLC's native Open dialog/Movies sidebar instead. An attempted rapid Command-Shift-G sequence did not navigate; no success claimed for it.

Default playback created a black video window. Media Information showed the actual local file path and262decoded video blocks,0displayed frames,0lost frames. This is not successful playback or a frame-rate measurement.

A second launch with verbose logging reproduced the failure. Native logs repeatedly report:

```text
caopengllayer error: Failure to create CGL context!
macosx error: Initialization of open gl view failed
main debug: no vout display modules matched
main error: video output creation failed
```

A separate test used ordinary options --avcodec-hw=none --vout=macosx. It still logged macosx OpenGL-view initialization and video-output creation failures. It exited0 after dismissing the first-run update prompt and normal GUI Quit; an exit0 does not establish successful playback.

The earlier verbose instance remained live after an attempted Quit. Actual native sample540 shows its main thread running a Sparkle-triggered NSApplication modal loop. This supports a pending modal dialog, not an established teardown deadlock. The exact test instance was terminated with SIGTERM after capture; wrapper status143. A later ps showed no remaining VLC instance. Full101639byte sample transferred compressed and verified against guest MD5 `96aaac83285d95dc3aa0f5931700df6f`: logs/vlc-default-quit.sample.txt. The first uncompressed transfer was interleaved with kernel output; it is not used as the verified sample.

## Source-supported explanation and next graphics work

VideoLAN's exact3.0.24 source was fetched unchanged for inspection:

- https://github.com/videolan/vlc/blob/3.0.24/modules/video_output/caopengllayer.m requests kCGLPFAAccelerated and kCGLPFANoRecovery when choosing its pixel format.
- https://github.com/videolan/vlc/blob/3.0.24/modules/video_output/macosx.m requests NSOpenGLPFAAccelerated and NSOpenGLPFANoRecovery in its native view.

Sources retained in downloads/vlc-3.0.24-{caopengllayer,macosx}.m. Apple's pixel-format documentation explains accelerated selection/no software recovery: https://developer.apple.com/library/archive/documentation/GraphicsImaging/Conceptual/OpenGL-MacProgGuide/opengl_pixelformats/opengl_pixelformats.html .

The independent native CGL probe on this profile reports Apple Software Renderer/OpenGL2.1. Together, the runtime errors and actual source requirements support accelerated-context selection as the present output blocker. No GPU/Metal acceleration exists in the current tested configuration, and disabling hardware decoding does not supply an accelerated display context. A usable graphics implementation or an independently verified compatible output path is required. No renderer capability flags were fabricated, and the downloaded app remains unchanged.

## Evidence

- apple-vlc-payload-boot.log, apple-vlc-media.log, apple-vlc-mount.log, apple-vlc-hdi-live2.log
- apple-vlc-install.log, apple-vlc-signature.log, apple-vlc-install-status.log
- apple-vlc-first-launch.png, apple-vlc-open-file.png, apple-vlc-default-video-a.png
- apple-vlc-default-info.png, apple-vlc-default-statistics.png
- apple-vlc-debug-read.log, apple-vlc-output-modules.log, apple-vlc-software-read.log, apple-vlc-final-check.log
- vlc-default-quit.sample.txt, apple-vlc-sample-gz.log

Current VM still uses services-catalina-rtc.vmdk and the same populated root; SATA0:2 now carries the VLC transfer disk. Unrelated VMs were preserved. Clean-machine packaging, Monterey and the final concurrent alternative desktop remain separate unfinished requirements.
