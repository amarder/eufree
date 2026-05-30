# eufree

CLI to read weight data from **Eufy Smart Scales** over Bluetooth.

## Install

```bash
pip install git+https://github.com/amarder/eufree.git
```

## Usage

1. Run `eufree` at the command line
2. Step on the scale - the scale turns on and starts advertising
3. The tool connects and waits for weight data
4. When the scale settles and sends its final reading, the tool prints the result, logs it, and exits

Output is written to `eufree_log.jsonl` (one JSON object per weigh-in).
