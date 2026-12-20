# ROCK 3A · SPI-Sicherung vom 19.12.2026

Nur für diesen ROCK 3A (4 GB, RK3568, Macronix MX25U12835F, JEDEC c22538, 16 MiB NOR, 4096 Byte Löschblock). Vertraulich aufbewahren. Kann gerätespezifische Daten enthalten. Kein Abbild für eine SSD oder für andere Boards.

- `spi-original.bin`: vollständige Sicherung ab Byte 0, exakt 16.777.216 Bytes. Original: Armbian U-Boot/SPL 2017.09, erstellt 29.07.2024. Primäre und sekundäre GPT der Sicherung geprüft.
- Zweite Kopie auf der 128-GB-NVMe: `/root/rock3a-spi-20261219-15585aec/spi-original.bin`. Beide Kopien stimmen mit dem vor dem Eingriff mehrfach gelesenen Chip überein.
- `SHA256SUMS`: Prüfsumme des Originals. Im Sicherungsordner prüfen: `shasum -a 256 -c SHA256SUMS`.
- `flash.log`: Protokoll des abgeschlossenen Updates. `verified`: SHA-256 des **neuen** vollständigen 16-MiB-Flashs, nicht des Originals. Nicht mit `SHA256SUMS` verwechseln.

## Update und Prüfung

Armbian 26.11.3 ROCK 3A Current, U-Boot 2026.04-S88dc-P1c02-H6127-V3feb-Bd800-R448a, gebaut 13.11.2026. Originalarchiv und Signatur geprüft, alle acht FIT-Hashes sowie Boardkennung geprüft. Eingabedatei: `../build/spi-rock3a-202604/firmware/u-boot-rockchip-spi.bin` (1.683.456 Byte). Der installierte SPI-Bereich wurde mit Debians flashcp 2.3.0 im Modus „nur abweichende Blöcke“ aktualisiert, nicht komplett gelöscht. 379 von 411 Blöcken geändert. Alle nachfolgenden Bytes einschließlich vnvm und bisheriger Backup-GPT blieben unverändert. Das alte primäre GPT-Layout ist nicht mehr aktiv. Keine automatische GPT-Reparatur am SPI vornehmen.

| SHA-256 | Gegenstand |
|---|---|
| `15585aec9d3195796494302a2ed2aefc189334a9db593845bf60d9fb489a8e6f` | vollständiger SPI vor Update |
| `1e75293f4026163fd112b4f2182722fa7d349a0f3335f3e613e388063657c4a3` | neues Armbian-SPI-Binary |
| `2ddb0c5583b6a43776ab661b423722cfe6a1939a24d6510e49708e1f503078d3` | vollständiger SPI nach Update, zweimal bestätigt |

## Erster Start und Wiederherstellung

Der erste geordnete Neustart am 19.12.2026 mit der 128-GB-NVMe war erfolgreich. Boot-ID vorher: `708961bc-07c6-46b4-bcec-70b89faedcf8`, danach: `6e377f71-6461-40c6-82ad-3d9528e1c78d`. Der laufende DeviceTree meldet in `/chosen/u-boot,version` ausdrücklich `2026.04_armbian-2026.04-S88dc-P1c02-H6127-V3feb-Bd800-R448a`. SPI-Prüfsumme, beide Sicherungen, Kernel, initrd, boot.scr und Board-DTB nach dem Neustart erneut geprüft. Debian lief von `/dev/nvme0n1p2`, PCIe 8 GT/s ×2, vier Kerne, Ethernet 1 Gbit/s, DRM HDMI-A-1 aktiv mit 1920×1080 bei 60 Hz. Kein Test des Kaltstarts oder der 512-GB-SSD.

Falls SSH ausbleibt, zuerst im Router nach neuer IP oder MAC suchen. Keine fremden SSH-Hostschlüssel bestätigen. Der erwartete ED25519-Fingerprint des bisherigen Debian lautet `SHA256:1p6BUzTDVRLJuwaG1PyCLufBG94HNmbaXumK49aKY7o`.

Bei einem Fehlschlag ist der microSD-Slot nicht verfügbar. Für die Wiederherstellung per USB-Maskrom zuerst die genaue Boardrevision und den passenden RK3568-Loader prüfen. Vor Schreibzugriffen andere Speicher entfernen und **SPI NOR als Ziel** bestätigen. Für einen vollständigen Rückweg ausschließlich die verifizierte 16-MiB-Originalkopie ab Offset 0 auf diesen SPI zurückspielen und danach den gesamten Chip vergleichen. Nicht das NVMe-Image, eine temporäre Loader-Datei oder den neuen Teil-Flash als Original verwenden. USB-Maskrom und Wiederherstellung wurden nicht am Board getestet.

[Radxa ROCK 3A: SPI und Maskrom](https://wiki.radxa.com/Rock3/install/spi) · [Radxa: RKDevTool](https://docs.radxa.com/en/rock3/rock3a/low-level-dev/rkdevtool) · [Armbian-Boardprofil](https://github.com/armbian/build/blob/main/config/boards/rock-3a.conf)
