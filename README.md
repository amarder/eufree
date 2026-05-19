# eufree

CLI tool to read weight data from **Eufy BodySense Smart Scale (T9140)** over Bluetooth Low Energy.

## Install

```bash
pip install .
# or
pip install git+https://github.com/YOUR_USER/eufree.git
```

## Usage

```bash
eufree                 # scan → connect → read weight (step on the scale)
eufree --timeout 60    # wait up to 60 s
eufree -v              # show raw notification bytes
eufree -l my_log.jsonl # log readings to a custom file
```

1. Run `eufree`  
2. Step on the scale — the scale turns on and starts advertising  
3. The tool connects and waits for weight data  
4. When you step off (final reading), the tool prints the result, logs it, and exits  

Output is written to `eufree_log.jsonl` (one JSON object per reading).

## How it works

The T9140 requires a GATT connection (unlike newer Eufy models that broadcast in advertisements).  
`eufree` scans for the device, connects, subscribes to the notify characteristic (`4143f7b2-…`),  
decodes the notification payload, and prints/logs the weight reading.

## Credits

Protocol reverse-engineered by these open-source projects:

- [bdr99/eufylife-ble-client](https://github.com/bdr99/eufylife-ble-client) — Python BLE client for EufyLife scales
- [lyntoo/ha-eufylife-ble](https://github.com/lyntoo/ha-eufylife-ble) — Home Assistant integration supporting multiple Eufy models
