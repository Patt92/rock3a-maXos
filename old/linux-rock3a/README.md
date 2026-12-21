# ROCK 3A – Debian 13 NVMe-Diagnose

Eigenständiges, angepasstes Testimage für den ROCK 3A (RK3568, 4 GB). Kein macOS, kein Update für eine vorhandene Installation. Es ist kein unverändertes oder von Armbian signiertes Endprodukt. Es installiert keinen SPI-Bootloader und erwartet, dass die vorhandene Firmware die NVMe starten kann. Die HATs können montiert bleiben.

## Ein Testlauf ohne UART

1. Auf dem Mac im Ordner mit dem Image `shasum -a 256 -c SHA256SUMS` ausführen. Alle Dateien müssen OK melden.
2. **Nur auf eine entbehrliche NVMe schreiben.** Das Schreiben des kompletten Abbilds zerstört die bisherige Partitionierung und damit den Zugriff auf APFS/Malum. Die funktionierende Armbian-SSD und andere Datenträger am besten vorher abziehen. Keine alte disk-Nummer wiederverwenden. Vorher sichern. In balenaEtcher die Datei `ROCK3A-Debian13-Diag.img.xz` und die richtige SSD auswählen, Verifikation abwarten. Bei macOS-Rückfrage zu ext4 „Ignorieren“, nicht initialisieren oder reparieren. Sicher auswerfen.
3. Board stromlos machen, Test-NVMe einsetzen. Keine konkurrierende Boot-SD oder USB-Platte verwenden. Keinen SPI- oder eMMC-Inhalt verändern. Erster Lauf: ohne Ethernet, HDMI zunächst abgezogen. Nach etwa 45–60 Sekunden den bereits eingeschalteten Monitor anschließen. So lassen sich die frühen und späten DRM-Messungen vergleichen. Keine Tastatureingabe nötig. Es gibt keinen grafischen Desktop.
4. Etwa fünf Minuten Zeit lassen. Der Dienst versucht die blaue Linux-Heartbeat-LED und schreibt Statuszeilen auf tty1. Etwa drei Minuten **nach Start des Dienstes** fordert er ein geordnetes Ausschalten an. Das ist kein harter Timer ab Einschalten. Die Power-LED oder einzelne HATs können trotz Shutdown versorgt bleiben. Eine konstante LED ist kein Ergebnis. Nie die NVMe im laufenden Betrieb ziehen. Vor Ausbau Board vollständig ausschalten und Strom trennen.
5. SSD zurück an den Mac. Bei eingebundener FAT-Partition `python3 -I lesen.py` im Paketordner ausführen. Nur lesend, ohne sudo. Falls nötig die richtige 256-MiB-Partition über das Festplattendienstprogramm einhängen. Das Skript sucht nach R3ID.TXT, nicht nach der wechselnden Disknummer. Ausgabe zuerst teilen, nicht ungeprüft alle Logs: IP/MAC, Hardware-IDs und andere lokale Daten können enthalten sein.

## Was lässt sich daraus schließen?

| Datei auf ARMBI_BOOT | Aussage |
|---|---|
| `R3ID.TXT`, `INFO.TXT`, `SHA256.TXT` | Schon vor dem Start vorhanden, kein Bootnachweis. |
| `U1START.TXT` / `U2INIT.TXT` / `U3IMAGE.TXT` | U-Boot hat das Skript erreicht / initramfs / Kernel in erwarteter Länge geladen. |
| `U4RAM.DTB` | DTB aus dem Arbeitsspeicher **vor** den Firmware-Anpassungen; der Auswerter vergleicht sie mit dem Release. |
| `U5BOOTI.TXT` / `U6RETURN.TXT` | Kurz vor Linux-Übergabe / booti ist unerwartet zurückgekehrt. |
| `K1.TXT`, `K1.LOG` | Linux und initramfs können auf die NVMe-FAT schreiben, noch vor der Root-Suche. |
| `K2.TXT`, `K2.LOG` | ext4-Root gemountet, noch vor dem Wechsel zu systemd. |
| `STATUS.TXT`, `LAST.TXT`, `LOGS/<ID>/` | Debian-Dienst gestartet. S00, S05, S20, S60, S120, S180 sind nominelle Sekunden; tatsächliche Zeit steht in den Dateien. `S180` beweist keinen abgeschlossenen Shutdown. |
| `LIVE.DTB`, `DMESG.LOG`, `JOURNAL.LOG` | Aktiver DTB, sofern vom Kernel exportiert, Kernelring und letzte 900 Journalzeilen. Messungen umfassen PCIe-Link, Netzwerk, Temperatur, DRM-Status, Modi, EDID-Länge und soweit zugänglich Takte und Regler. |

Die Firmware muss `fatwrite` unterstützen, sonst fehlen U-Marker; Linux protokolliert unabhängig davon. Wenn bereits das Laden von der NVMe scheitert, kann das Laufwerk den Fehler nicht selbst protokollieren. Auch ein sehr früher Kernelabbruch kann keine K-Dateien hinterlassen. Fehlende Logs sind daher **kein Beweis** für eine defekte DTB. Bei Wiederholungen U-Marker vorher archivieren und von der Diagnose-FAT entfernen. Diese haben keine Boot-ID. K1/K2 und LAST können ebenfalls von älteren Versuchen stammen; Boot-IDs vergleichen. Eine fehlende oder wechselnde Anzeige bei vollständigen S-Messungen ist kein Bootstillstand.

Optional jeweils eine leere Datei **vor dem Boot** ins Hauptverzeichnis der Diagnose-FAT legen: `HDMI720.TXT` fordert `video=HDMI-A-1:1280x720@60D` an, `HDMIOFF.TXT` deaktiviert diesen Anschluss, `STAYON.TXT` verhindert das automatische Abschalten. Standard ist automatische Monitordetektion; die Modi sind Anforderungen an Linux, keine Garantie für ein Bild. Bei mehreren HDMI-Dateien hat OFF Vorrang. Kein LAN nötig; bei Kabel DHCP. SSH ist maskiert. Nur in vertrauenswürdiger Umgebung betreiben: Armbian-Erstanmeldung an der lokalen Konsole. Kein automatisches Vergrößern der Partitionen. Diagnosemedium, nicht als Dauersystem aktualisieren: FAT und /boot im ext4 sind nicht synchronisiert.

## Basis und Bootweg

Armbian 26.11.3 Trixie Minimal, Kernel 6.18.65-current-rockchip64. Signatur des Quellarchivs geprüft mit dem veröffentlichten Fingerabdruck DF00FAF1C577104B50BF1D0093D6889F9F0E78D5. SHA-256 des Originalarchivs: 9a901878be1b4ba7023d7e92a09e783c4e97771dd67e91b99024f5c1cbca8510. Die neue DTB gehört zum Kernel; die ältere DTB ist nicht untergemischt. Aktiv: PCIe3x2 an fe280000, PHY fe8c0000, VOP2 fe040000 und HDMI fe0a0000 mit RK809 LDO1/LDO9. Linux lädt den PCIe-PHY aus der initramfs. Keine individuellen HAT-Overlays.

Firmware → NVMe → GPT/erste FAT → boot.scr → uInitrd, Image und dtb/rockchip/rk3568-rock-3a.dtb → booti → initramfs → ext4 per UUID → systemd. Das Armbian-Original hat eine ext4-Partition. Der Diagnoseaufbau folgt der funktionierenden Zweipartitionen-Referenz: GPT, 512-Byte-Sektoren, Sektoren 34–32767 unverändert aus dem Original, FAT32 Microsoft Basic Data ab 32768 mit 524288 Sektoren und gesetztem Legacy-Boot-Attribut, ext4 ab 557056. Das ist nicht die Bestätigung, dass der Boot-ROM den Loader auf der NVMe ausführt. Bei größerer SSD liegt die Backup-GPT zunächst am Ende des 3-GiB-Abbilds. Das führte im Test zu einer Linux-Warnung, nicht zum Abbruch. Keine automatische GPT-Reparatur.

## Build und Test (Linux)

Aus dem Projektstamm mit Python 3.11+, e2fsprogs, util-linux, mtools, dosfstools, dtc/fdtget, GNU cpio, xz, U-Boot mkimage/dumpimage. Keine Root-Rechte, keine Loop-Mounts. Zielverzeichnis darf noch nicht existieren. Nur das passende, zuvor geprüfte und entpackte Armbian-Image verwenden. Pro Build werden UUIDs und eine neue Kennung vergeben, daher keine bitgleiche Neuerzeugung.

```bash
python3 -I old/linux-rock3a/build.py build/debian-rock3a/original/armbian.img build/debian-rock3a/work/rebuild
```

```bash
python3 -I old/linux-rock3a/verify.py build/debian-rock3a/work/rebuild/ROCK3A-Debian13-Diag.img build/debian-rock3a/original/armbian.img
```

Die getestete Version bootete unter QEMU 11.1.4, virt/GICv3, 4 × Cortex-A55, 4096 MiB, ohne NIC und Display, mit Debian U-Boot 2025.01 über ein emuliertes NVMe-Gerät mit 512110190592 Bytes. Der VM-Zweig lädt und sichert die Board-DTB, ersetzt sie dann durch die QEMU-DTB. Der Test umfasst daher **nicht** RK3568-DDR, SPI-U-Boot, PCIe-PHY, echte HDMI-Hotplug-Ereignisse oder die Board-Abschaltung. Das serielle VM-Protokoll sowie die FAT-Belege befinden sich lokal unter `build/debian-rock3a/work/v2/`. Im VM-Log: GPT-Warnung sowie fehlendes SSH-VSOCK im Emulator. SSH ist für diesen Test deaktiviert. Bei S180: multi-user.target active, 0 fehlgeschlagene Units. Abschaltung nach 212,77 Sekunden Kernelzeit.

Quellen: https://dl.armbian.com/rock-3a/archive/ • https://docs.armbian.com/getting-started/choosing-an-image/ • https://github.com/armbian/build/blob/main/config/boards/rock-3a.conf • https://docs.radxa.com/en/rock3/rock3a/radxa-os/display • https://docs.radxa.com/en/rock3/rock3a/system-config/rsetup • https://github.com/u-boot/u-boot/blob/v2026.04/include/configs/rk3568_common.h • https://github.com/torvalds/linux/blob/v6.18/Documentation/fb/modedb.rst
