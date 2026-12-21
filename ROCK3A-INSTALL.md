# Malum auf dem Radxa ROCK 3A – Kurzanleitung

Ein Klon, eine IPSW, ein Befehl. Gebaut wird entweder komplett auf dem Mac oder in zwei
Schritten (Linux: BOOT-Dateien, Mac: APFS-Image).

## Bauumgebung: Mac bevorzugt

Der vollständige Ablauf (Kernel/BOOT **und** APFS-Image) ist für einen Apple-silicon-Mac mit
Xcode Command Line Tools und Homebrew-LLVM gedacht. macOS bringt `/usr/bin/aea` und
`libcompression` mit; für die IPSW-Extraktion ist nichts weiter nötig.

**Linux baut nur die Kernel-/BOOT-Hälfte.** Offene TODOs für Linux-Builds:

- **liblzfse:** Für eine frische IPSW-Extraktion braucht Linux `liblzfse` (z. B. Paket
  `liblzfse1`) oder `MALUM_LZFSE_SO` auf die Bibliothek. Auf dem Mac entfällt das.
- **Profilwechsel in `images/boot`:** Der Ordner wird beim Bauen nicht geleert. Vor einem
  `boot` mit anderem `log`-Schalter den Ordner selbst leeren; TODO: profilgenaues Aufräumen.
- **Mac-Image:** `image`/`all` (APFS) bleibt macOS vorbehalten.

## Was du brauchst

- Apple-silicon-Mac mit macOS, Xcode Command Line Tools (`xcode-select --install`) und
  Homebrew-LLVM (`brew install llvm`) für den Kernel-Build.
  Der Cross-Compiler wird aus `clang`/`ld.lld` erzeugt; nichts wird systemweit installiert.
- Deine eigene **UniversalMac 27.2.1 (26B131)** IPSW.
- Die Board-DTB `rk3568-rock-3a.dtb` (Armbian-ROCK-3A, 125.536 Byte) für das Log-Profil.
- Optional: dein öffentlicher SSH-Schlüssel als `downloads/authorized_keys`.
- NVMe-SSD im M.2-Slot (>= 32 GB; alles darauf wird beim Schreiben überschrieben).

## Einrichten

```bash
cp config/rock3a-image.example.json config/rock3a-image.json
chmod 600 config/rock3a-image.json
```

Dateien ablegen:

```text
downloads/UniversalMac_27.2.1_26B131_Restore.ipsw
downloads/rk3568-rock-3a.dtb
downloads/authorized_keys          # nur wenn ssh.enabled
```

Die wichtigsten Schalter in `config/rock3a-image.json`:

| Schlüssel | Bedeutung |
|---|---|
| `log` | RAM-Bootlog + Watchdog + `R3ID.TXT` (Auslesen mit `scripts/rock3a-mlog.py`). `false`: einfaches Startprofil ohne Log. |
| `verbose` | Textkonsole mit `-v` statt Bootlogo. |
| `account.name`, `account.password`, `account.auto_login` | Benutzer (uid 501); die Ersteinrichtung wird übersprungen. Das Passwort bleibt leer und wird dann beim Start abgefragt oder aus `MALUM_PASSWORD` gelesen. Steht es in der Datei, muss diese `0600` sein. |
| `ssh.enabled`, `ssh.authorized_keys`, `ssh.root` | sshd mit deinem Schlüssel; `root` legt ihn für root statt für den Benutzer ab. |
| `graphics.present`, `graphics.mfb`, `graphics.metal` | Bildausgabe, IOMobileFramebuffer, Metal-Dienst. |
| `graphics.present_test` | Die drei Testkästchen mit Pfeil. **Standard: aus.** |
| `size`, `out` | Image-Größe (mkfile-Syntax) und Zieldatei. |

Prüfen:

```bash
./rock3a-image check
```

## Bauen

Alles auf dem Mac:

```bash
./rock3a-image all
```

Oder getrennt:

```bash
./rock3a-image boot     # images/boot: Kernel, boot.scr, DTB, Token
./rock3a-image image    # images/malum-rock3a.img (fragt nach sudo)
```

Nur Linux (Boot-Dateien), danach `images/boot` auf den Mac kopieren und dort `image` ausführen:

```bash
./rock3a-image boot
```

Der Image-Schritt braucht macOS (`/usr/bin/aea`, APFS). Er baut System/Data/Preboot, legt
Benutzer und SSH-Schlüssel an und setzt das xART-Rollenattribut. Liegt ein Metal-Bundle unter
`build/rock3a-metal-mfcpu/` (oder `build/rock3a-metal-bundle/`), wird es installiert und seine
CDHashes kommen beim Packen in den TrustCache; dann bleibt WindowServer aktiv. Bauen lässt es
sich nach dem Darwin-Build (`docs/ROCK3A.md`, Abschnitt mfcpu) mit:

```bash
python3 scripts/build-rock3a-metal-bundle.py --out build/rock3a-metal-mfcpu/MalumRock3aMetal.bundle
```

## Auf die SSD schreiben

```bash
diskutil list external physical
```

Die richtige SSD anhand von Name, Größe und Layout bestimmen (nie nur anhand der Nummer),
dann:

```bash
diskutil unmountDisk /dev/diskN
```

```bash
sudo dd if=images/malum-rock3a.img of=/dev/rdiskN bs=4m
```

Danach `sync` und `diskutil eject /dev/diskN`. Das Image ist ein vollständiges Plattenabbild
und überschreibt die bestehende Partitionierung.

## Nach dem Start

- Erststart dauert (Spotlight, Caches). Benutzer und Passwort stammen aus der Konfiguration;
  die Ersteinrichtung entfällt.
- Konsole/Logs bei `log: true`: nach einem Reset schreibt U-Boot den RAM-Log nach `/R3LOG` auf
  die BOOT-Partition (Watchdog nach einigen Minuten). Auslesen:

```bash
python3 scripts/rock3a-mlog.py lesen /Volumes/BOOT
python3 scripts/rock3a-mlog-read.py /Volumes/BOOT/R3LOG
```

- Ist `log: false`, gibt es weder Token noch Watchdog; Logs nur über SSH bzw. den Textkonsolen-Modus.
- Der Metal-Dienst läuft auf der CPU (`malum-metal/rock3a/cpu/`); Mali-G52 wird nicht angesprochen.

## macOS 27.3

Noch nicht portiert. Kernel-Patches, Shim-Hooks und KPI-Adressen sind an 26B131 gebunden;
eine andere Build-Version wird mit einer klaren Meldung abgelehnt, statt ein kaputtes Image zu
bauen. Siehe [docs/ROCK3A.md](docs/ROCK3A.md).
