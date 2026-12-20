"""Hardware pinout and runtime configuration for ravyn-pico-bmc (Pico WH -> Pi 5)."""

# === Verified Raspberry Pi Pico WH <-> Raspberry Pi 5 Pin Map ===
# Physical Pin 1 = GP0 (UART0 TX) -> Pi 5 J14 Pin 3 (RX)  [or 40-pin Pin 10 / GPIO15]
# Physical Pin 2 = GP1 (UART0 RX) -> Pi 5 J14 Pin 1 (TX)  [or 40-pin Pin 8  / GPIO14]
# Physical Pin 3 = GND            -> Pi 5 J14 Pin 2 (GND) [or 40-pin Pin 6  / GND]
# Physical Pin 4 = GP2 (PWR_BTN)  -> Pi 5 J2 Round Pad (active-low open-drain; NPN/N-MOSFET recommended)
# Physical Pin 5 = GP3 (PWR_SENSE)-> Pi 5 40-pin Pin 1 (3V3_SYS) via 10k series resistor (optional)

UART_ID = 0
UART_TX_PIN = 0          # Physical Pin 1
UART_RX_PIN = 1          # Physical Pin 2
UART_BAUD = 115200
UART_RXBUF_BYTES = 16384

# Power button control (Pi 5 J2 header: 3.3V DA9091 pull-up, active-low to GND)
PWR_BTN_PIN = 2          # Physical Pin 4
# Set True if using an inverting NPN transistor / N-MOSFET (GPIO HIGH turns transistor ON -> pulls J2 LOW).
# Set False if direct-wired open-drain (GPIO OPEN_DRAIN value(0) pulls J2 LOW, value(1) floats Hi-Z).
PWR_BTN_ACTIVE_HIGH_DRIVER = False

# Optional Pi 5 3.3V rail sense (reads 1 when Pi 5 is ON, 0 when halted with POWER_OFF_ON_HALT=1)
PWR_SENSE_PIN = 3        # Physical Pin 5 (connect to Pi 5 Pin 1 3V3 via 10k resistor)
PWR_SENSE_ENABLED = True

# Timing constants (milliseconds)
PWR_TAP_MS = 250         # Short press: power ON from halt, or OS power-button event
PWR_HARD_OFF_MS = 6500   # Pi 5 PMIC DA9091 force-off threshold (verified 6.5s clean cut)
PWR_CYCLE_GAP_MS = 1800  # Wait between hard-off release and wake tap

# Ring buffer size in RAM for Pi 5 serial log history
RING_BUFFER_BYTES = 32768

# Optional Wi-Fi configuration (leave WIFI_SSID = "" for USB-only mode)
WIFI_SSID = ""
WIFI_PASSWORD = ""
HTTP_PORT = 80
API_TOKEN = ""           # Optional bearer/header token for HTTP endpoints

# Runtime BOOTSEL button polling (0 disables; keep >= 150ms since rp2.bootsel_button briefly pauses XIP)
BOOTSEL_POLL_MS = 200
