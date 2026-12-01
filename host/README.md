# sbslink (host tool)

Windows/Linux command-line tool and desktop GUI for Smart Battery System (SBS)
gauges, talking through the `sbslink-bridge` ESP32 firmware. Wiring, safety and
the full command reference are in the [project README](../README.md).

```
pip install -e .
sbslink ports                  # find the bridge
sbslink ping                   # check it answers
sbslink scan                   # list bus addresses (gauge: 0x0B)
sbslink wait                   # wait until the gauge answers (wiring / waking a pack)
sbslink --chip auto detect     # identify the chip family
sbslink status                 # one telemetry read
sbslink --chip auto dump       # everything readable -> logs/dump-*.json
sbslink log --count 60         # telemetry -> logs/telemetry-*.csv
sbslink read 17                # any word (or --block) command
sbslink shell                  # raw bridge protocol
sbslink chips                  # supported families and their service operations
sbslink keys                   # your local keyring
sbslink gui                    # desktop GUI (also: sbslink-gui)
```

State-changing operations (`sbslink service ...`) need `--allow-write`, a
typed confirmation and firmware built with writes enabled.

Development: `pip install -e . pyflakes`, then `python -m pyflakes sbslink tests`
and `python -m unittest discover -s tests`. `sbslink --port demo ...` and
`sbslink gui --demo` run against a simulated pack (see CONTRIBUTING.md).
