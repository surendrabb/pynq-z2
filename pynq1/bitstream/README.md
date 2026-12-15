# bitstream

`base.bit` is the PYNQ base overlay's bitstream. It ships in the board image at
`/home/xilinx/pynq/overlays/base/base.bit` and is **not** committed here
(`*.bit` is gitignored — it is a binary artefact).

Deploy behaviour:

- If a `.bit` exists in this folder, `deploy_remote.sh` copies it over the
  board's base overlay, then the hold/capture scripts load it by the standard
  name.
- If not, deploy only verifies the board already has one and prints its
  checksum, so you can see which build is live.

To pin the exact build used for a run:

```
cp /path/to/your/base.bit pynq1/bitstream/base.bit
PASS_PI=... PASS_BENCH=... PASS_BOARD=... ./passthrough/deploy_remote.sh
```

Checksum recorded per run:

```
sha256sum /home/xilinx/pynq/overlays/base/base.bit
```

For a custom overlay (channel C with `tinycnn`, or the voter on the other
board) build it in Vivado 2022.1 and drop the produced `.bit` here under the
matching role name; the deploy copies whatever is present.
