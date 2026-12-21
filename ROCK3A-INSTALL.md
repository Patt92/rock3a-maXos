# ROCK 3A · Profil einrichten und Logs abrufen

**Stand: macOS 27.2.1 (26B131) und 27.3 (26C62).** Jede der beiden Kernelversionen wird am
`__TEXT_EXEC`-Layout erkannt; alle Patchstellen sind mit ihrem erwarteten Befehl hinterlegt, ein
falscher Kernel wird abgelehnt statt verändert. Der 27.3-Pfad ist auf dem Host bis zu den
BOOT-Dateien gebaut, aber **nicht auf dem ROCK gestartet**. Profil und Logabruf lassen sich
unabhängig vom Image-Bau verwenden. Der Mac-Ablauf ist noch nicht durchgängig funktionsfähig.
`check` ist **keine Freigabe zum Flashen**. Die Befehle unten schreiben nicht auf die NVMe.

## 1. Profil anlegen

Im Projektordner mit Python 3.10 oder neuer. Für die Vorprüfung die eigene
`UniversalMac_27.2.1_26B131_Restore.ipsw` oder `UniversalMac_27.3_26C62_Restore.ipsw` in
`downloads/` legen. Liegt dort genau eine
IPSW, schlägt der Assistent sie beim ersten Mal vor. Ein Profil lässt sich auch vorab anlegen.

```bash
./rock3a-image configure
```

Enter übernimmt die Vorgabe. Ein vorhandenes Profil wird nur nach Bestätigung ersetzt.
Der Assistent schreibt `config/rock3a-image.json` mit Rechten `0600`; für ein zweites Profil
z. B. `./rock3a-image --config config/labor.local.json configure` verwenden.
`--config` steht immer **vor** dem Unterbefehl. Relative Pfade im Profil beziehen sich auf das Projekt.

| Einstellung | Verhalten |
|---|---|
| `os`, `ipsw` | `27.2.1` (26B131) oder `27.3` (26C62); muss zur IPSW passen. |
| `verbose`, `graphics.present_test` | Textkonsole und die drei RGB-Kästchen mit Pfeil sind standardmäßig aus. |
| `log` | Standard aus. **Diagnoseboot**, kein Logabruf: kann das Board per Watchdog neu starten und danach abschalten. Benötigt die passende `rk3568-rock-3a.dtb`. Aktuell kein vollständiges Diagnose-Image, siehe unten. |
| `fetch_logs` | Standard aus. Erlaubt nur den **manuellen SSH-Abruf** von diesem Rechner. Keine automatische Verbindung. |
| `ssh.enabled`, `ssh.root` | Standard aus. Für neue Images genau **einen öffentlichen** OpenSSH-Schlüssel ohne Optionen angeben, z. B. `downloads/authorized_keys`. Kein privater Schlüssel. Aus bedeutet: keine Aktivierung durch den Installer; kein Abschalten bestehender Dienste. |
| `skip_setup` | **`true` (Standard):** Admin vorab anlegen, Ersteinrichtung überspringen. **`false`:** kein Konto, keine Passwortabfrage beim Build und kein Auto-Login. Das Konto soll beim ersten Start im macOS-Assistenten entstehen. Dafür ist ein funktionierender WindowServer nötig; auf dem ROCK nicht verifiziert. |
| `account.name`, `account.auto_login` | Nur bei `skip_setup: true`. Der Assistent speichert kein Passwort. Die Eingabe erfolgt beim Image-Schritt, sofern `MALUM_PASSWORD` nicht gesetzt ist. Auto-Login aus lassen: das Passwort wäre wiederherstellbar und bliebe auch im Build-Ordner. |
| `graphics.metal` | Fordert das Gerät an. Baut kein Bundle und konfiguriert WindowServer nicht vollständig. |

Bei `skip_setup: false` bleiben `account.password` leer und `account.auto_login` aus.
Der Profilname wird nicht verwendet. Benutzer-SSH entfällt; Root-SSH wird nicht automatisch aktiviert.

## 2. Voraussetzungen prüfen

```bash
./rock3a-image check
```

Prüft Profil, IPSW-Version, lokale Werkzeuge und freien Platz. Für den Mac sind Apple Silicon,
Xcode Command Line Tools, LLVM mit LLD und die macOS-APFS-Werkzeuge nötig. Der Planwert für
einen frischen Lauf beträgt zusätzlich zur IPSW 40 GB für Zwischendaten plus die Image-Größe.
`48g` sind 48 GiB (51,54 GB); dafür mindestens eine 64-GB-SSD mit 512-Byte-Logiksektoren einplanen.
Das Zielformat ist ein komplettes GPT-Rohimage (`.img`), keine ISO. `images/boot/` ist **kein** Plattenimage.

**Noch offen:** `image` und `all` übergeben `sudo` fehlerhaft. Im Diagnoseprofil stimmen die
Kernelnamen nicht überein, die DTB wird nicht mitkopiert und das Verzeichnis `R3LOG` nicht angelegt.
Ein frischer Klon enthält auch kein fertiges Metal-Bundle. Deshalb hier kein Schreibbefehl für die SSD.
[Board, U-Boot und Treiber](docs/ROCK3A.md) · [Vorlage](config/rock3a-image.example.json)

## 3. Bauumgebung: Mac bevorzugt

Der vollständige Ablauf (Kernel/BOOT **und** APFS-Image) ist für einen Apple-silicon-Mac mit
Xcode Command Line Tools und Homebrew-LLVM gedacht. macOS bringt `/usr/bin/aea` und
`libcompression` mit; für die IPSW-Extraktion ist nichts weiter nötig.

**Linux baut nur die Kernel-/BOOT-Hälfte.** Offene TODOs für Linux-Builds:

- **liblzfse:** Für eine frische IPSW-Extraktion braucht Linux `liblzfse` (z. B. Paket
  `liblzfse1`) oder `MALUM_LZFSE_SO` auf die Bibliothek. Ohne sie meldet `check` den Befund und
  `extract_ipsw.py` bricht ab. Auf dem Mac entfällt das.
- **Profilwechsel in `images/boot`:** Der Ordner wird beim Bauen nicht geleert. Vor einem
  `boot` mit anderem `log`-Schalter den Ordner selbst leeren; TODO: profilgenaues Aufräumen.
- **Mac-Image:** `image`/`all` (APFS) bleibt macOS vorbehalten; unter Linux nur `check`,
  `configure`, `boot` und `logs`.

## 4. Logs abrufen – zwei unabhängige Wege

**BOOT:** Vorhandene RAM-Abzüge vom bereits eingehängten BOOT-Volume lesen, gern schreibgeschützt.
Kein Profil, SSH, `sudo` oder früheres Mac-Paket nötig. Statt des Volumes geht auch ein lokaler Dump-Ordner.

```bash
./rock3a-image logs --boot /Volumes/BOOT
```

Liest `PANIC.BIN`, `MLOG.BIN` und das Paar `MSGHDR.BIN` / `MSGBUF.BIN` aus `R3LOG/` oder direkt
aus dem angegebenen Ordner. Der Kernelpuffer benötigt die zugehörige `MLOGLAYOUT.JSON` dort oder
im BOOT-Hauptverzeichnis. Der Abruf entfernt keine Marker und bereitet **keinen** neuen Diagnoselauf vor.

**SSH:** Im Profil `fetch_logs` einschalten. Das Board muss bereits erreichbar und sein Hostschlüssel
lokal bekannt sein. Die private Beispiel-IP durch die Adresse des eigenen Boards ersetzen.

```bash
./rock3a-image logs --ssh 192.168.1.50
```

Bei `skip_setup: false` den tatsächlichen Benutzernamen mit `--user` angeben. Sonst ist der
Standard `account.name`. Bei Bedarf `--user`, `--identity`, `--known-hosts` und `--host-alias`
angeben. OpenSSH verwendet keine benutzerspezifische SSH-Konfiguration und fragt nicht interaktiv nach
Passwörtern. Geschützte Schlüssel vorab im lokalen Agenten entsperren. Der SSH-Abruf liest nur die
letzten maximal 1 MiB pro verfügbarer Grafik-Logdatei unter `/private/tmp/`, keine RAM-Dumps.

Jeder erfolgreiche Abruf erzeugt einen eigenen privaten Ordner in `logs/`. Diese Daten bleiben lokal;
vor dem Teilen auf persönliche Inhalte prüfen. Keine Dateien gefunden oder Abruf fehlgeschlagen: Fehlermeldung
statt eines leeren Ergebnisordners.

## macOS 27.3 (26C62)

Profil, Übersetzer, EL1-Shim, Treiberinjektion, Packer und BOOT-Dateien unterstützen 27.3:

- **Erkennung:** Der Build wird aus `__TEXT_EXEC` (0xFB0000/0x28F8000) bestimmt. Die Werkzeuge
  lesen ihre Adressen aus [kernel_builds.py](malum-xlate/kernel_builds.py) und prüfen die dort
  erwartete Anweisung, bevor sie patchen.
- **Kernel-Patches:** dieselben Integritäts- und Bring-up-Patches wie 26B131: corecrypto-FIPS-HMAC
  (3 Stellen), FairPlayIOKit::start, SIP/CSR, APFS, AppleImage4, AppleKeyStore/xART, GICv2/GICv3
  und der Treiberhook.
- **Host-Ergebnis:** 539.372 Befehle übersetzt, FIPS=3, FairPlay=1; BOOT-Image 78,87 MiB aus 10
  TrustCaches (19.941 Einträge). Die Treiber liegen in freien FairPlay-Cipher-Bereichen:
  RO `0x8d29000`, RX `0x8db5b90`, RW `0xad8e270`.
- **FIPS-Selbsttest (gewollt):** Der Image-Builder ersetzt `/usr/libexec/cc_fips_test` wie bei
  26B131 durch `/usr/bin/true` und lässt das Original als `cc_fips_test.orig` liegen. Das ist
  fester Bestandteil der Portierung, keine Einschränkung: Der Selbsttest prüft die von Malum
  veränderten Codebytes; unverändert würde launchd nach ihm neu starten.
- **Nicht getestet:** Start auf dem ROCK, HDMI, Login.
- **Mac-Image:** `build_nvme_image.py --build 26C62` nutzt die 27.3-Imagedateien. Für die
  entschlüsselten Images fehlen noch Klartext-Pins; die AEA-Dateien werden über Manifest und
  `/usr/bin/aea` geprüft, das Ergebnis protokolliert und gestempelt.

Details: [docs/ROCK3A.md](docs/ROCK3A.md#macos-273-26c62).
