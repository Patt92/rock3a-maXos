# ROCK 3A: temporary U-Boot discovery probe. No OS, writes, GPIO or saved environment.
echo ROCK3A: poweroff probe in 8 seconds
if sleep 8; then
    poweroff
fi
exit 1
