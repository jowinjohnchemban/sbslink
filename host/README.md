# sbslink (host tool)

Windows/Linux command-line tool for Smart Battery System (SBS) gauges, talking
through the `sbslink-bridge` ESP32 firmware. See the project README for setup.

```
pip install -e .
sbslink ports          # find the bridge
sbslink status         # one telemetry read
sbslink dump           # everything readable -> logs/dump-*.json
sbslink chips          # supported chip families (--chip)
sbslink detect --query # identify the chip family
sbslink gui            # desktop GUI (also: sbslink-gui)
sbslink log            # telemetry -> logs/telemetry-*.csv
```
