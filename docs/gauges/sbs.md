# Standard SBS commands

Smart Battery Data Specification v1.1. Supported by every SBS gauge and
readable without unsealing. These are what `--chip sbs` reads, and what every family builds on (the default is `--chip auto`).

## SMBus framing

- Smart battery address: 7-bit `0x0B`.
- Word read: `S addr+W cmd Sr addr+R LSB MSB P` (little-endian).
- Word write: `S addr+W cmd LSB MSB P`.
- Block read/write: the first data byte is the byte count (max 32).
- PEC is optional in the spec and not used by the bridge.

## Commands

| Cmd | Name | Unit / type | sbslink field |
|---|---|---|---|
| `0x03` | BatteryMode | flags | `battery_mode` |
| `0x08` | Temperature | 0.1 K | `temperature` |
| `0x09` | Voltage | mV | `voltage` |
| `0x0A` | Current | mA, signed (+ = charging) | `current` |
| `0x0B` | AverageCurrent | mA, signed | `average_current` |
| `0x0C` | MaxError | % | `max_error` |
| `0x0D` | RelativeStateOfCharge | % | `relative_soc` |
| `0x0E` | AbsoluteStateOfCharge | % | `absolute_soc` |
| `0x0F` | RemainingCapacity | mAh (or 10 mWh if CAPM) | `remaining_capacity` |
| `0x10` | FullChargeCapacity | mAh (or 10 mWh if CAPM) | `full_charge_capacity` |
| `0x11` | RunTimeToEmpty | min | `run_time_to_empty` |
| `0x12` | AverageTimeToEmpty | min | `average_time_to_empty` |
| `0x13` | AverageTimeToFull | min | `average_time_to_full` |
| `0x14` | ChargingCurrent | mA (requested) | `charging_current` |
| `0x15` | ChargingVoltage | mV (requested) | `charging_voltage` |
| `0x16` | BatteryStatus | flags | `battery_status` |
| `0x17` | CycleCount | count, **read-only** | `cycle_count` |
| `0x18` | DesignCapacity | mAh | `design_capacity` |
| `0x19` | DesignVoltage | mV | `design_voltage` |
| `0x1A` | SpecificationInfo | packed | `specification_info` |
| `0x1B` | ManufactureDate | Day + Month·32 + (Year−1980)·512 | `manufacture_date` |
| `0x1C` | SerialNumber | number | `serial_number` |
| `0x20` | ManufacturerName | string | `manufacturer_name` |
| `0x21` | DeviceName | string | `device_name` |
| `0x22` | DeviceChemistry | string | `device_chemistry` |

`0x3C`–`0x3F` and `0x50` upwards are manufacturer-specific. See the chip
family docs.

Health indicator: FullChargeCapacity ÷ DesignCapacity.

## BatteryStatus `0x16`

| Bit | Flag | Meaning |
|---|---|---|
| 15 | OCA | Over-charged alarm |
| 14 | TCA | Terminate-charge alarm |
| 13 | — | Reserved (**not** a seal flag) |
| 12 | OTA | Over-temperature alarm |
| 11 | TDA | Terminate-discharge alarm |
| 10 | — | Reserved |
| 9 | RCA | Remaining-capacity alarm |
| 8 | RTA | Remaining-time alarm |
| 7 | INIT | Initialized |
| 6 | DSG | Discharging (0 = charging) |
| 5 | FC | Fully charged |
| 4 | FD | Fully discharged |
| 3:0 | EC | Last command error: 0 OK, 1 Busy, 2 Reserved, 3 Unsupported, 4 AccessDenied, 5 Over/Underflow, 6 BadSize, 7 Unknown |

## BatteryMode `0x03`

| Bit | Flag | Meaning |
|---|---|---|
| 15 | CAPM | Capacities reported in 10 mWh instead of mAh |
| 14 | CHGM | Charger broadcasts disabled |
| 13 | AM | Alarm broadcasts disabled |
| 9 | PB | Primary battery |
| 8 | CC | Conditioning cycle enabled |
| 7 | CF | Condition flag: relearn cycle requested |
| 1 | PBS | Primary/secondary battery supported |
| 0 | ICC | Internal charge controller |
