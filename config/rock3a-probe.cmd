# Standalone ROCK 3A diagnostic. No writes to storage or persistent environment.
# Linux rk3568-rock-3a.dts: /leds/led-0, blue heartbeat. U-Boot led-uclass
# derives blue:heartbeat, or uses the node name on older firmware.
echo ROCK3A: LED probe started
if led blue:heartbeat off; then
    setenv r3led blue:heartbeat
else
    if led led-0 off; then
        setenv r3led led-0
    else
        echo ROCK3A: no supported LED command or label
        exit 1
    fi
fi
sleep 1
led ${r3led} on
sleep 1
led ${r3led} off
sleep 2
setenv r3count 1
if part uuid nvme 0:2 r3uuid; then
    setenv r3count 2
    if test -e nvme 0:1 /malum_rock3a.img; then
        setenv r3count 3
    fi
fi
# Repeat three times. Only one LED is touched; the kernel is not executed.
for r3pass in 1 2 3; do
    led ${r3led} on
    sleep 0.4
    led ${r3led} off
    sleep 0.4
    if test "${r3count}" != "1"; then
        led ${r3led} on
        sleep 0.4
        led ${r3led} off
        sleep 0.4
    fi
    if test "${r3count}" = "3"; then
        led ${r3led} on
        sleep 0.4
        led ${r3led} off
        sleep 0.4
    fi
    sleep 2
done
led ${r3led} on
echo ROCK3A: end of probe, returning to firmware
exit 1
