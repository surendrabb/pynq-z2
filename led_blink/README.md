# PYNQ-Z2 LED Blink

A simple Verilog project that runs on the **PYNQ-Z2** development board, blinking the 4 user LEDs at approximately **1 second period** (~500 ms for each phase: ON/OFF).

Built and deployed entirely in **batch mode** — no GUI required.

---

## Hardware

| PYNQ-Z2 Feature | Pin | Signal |
|---|---|---|
| System clock | H16 | `clk` (125 MHz) |
| Reset button | D19 | `rst` (active-high) |
| User LED 0 | R14 | `leds[0]` |
| User LED 1 | P14 | `leds[1]` |
| User LED 2 | N16 | `leds[2]` |
| User LED 3 | M14 | `leds[3]` |

The FPGA part is the **Xilinx Zynq-7000 XC7Z020CLG400-1**.

---

## File Overview

| File | Purpose |
|---|---|
| `led_blink.v` | DUT — counter + LED driver Verilog module |
| `led_blink.xdc` | Pin constraints for the PYNQ-Z2 |
| `led_blink_tb.v` | Behavioral testbench |
| `create_project.tcl` | Creates the Vivado project |
| `build.tcl` | Full build pipeline (sim → synth → impl → bitstream) |
| `program.tcl` | Programs the board via USB (hw_server / Open Hardware Manager) |
| `load_bitstream.py` | Uploads and loads the bitstream remotely over SSH |

---

## Project Structure

```
all_projects/led_blink_PynqZ2/
├── create_project.tcl          # Create the Vivado project
├── build.tcl                   # Simulate → Synthesize → Implement → Bitstream
├── program.tcl                 # Program via USB (Open Hardware Manager)
├── load_bitstream.py           # Program remotely over SSH
├── led_blink.v                 # DUT: 125 MHz counter, 4-bit LED output
├── led_blink.xdc               # Pin constraints (PYNQ-Z2)
├── led_blink_tb.v              # Testbench
├── led_blink_PynqZ2/
│   └── led_blink_PynqZ2.runs/
│       ├── synth_1/            # Synthesis results
│       ├── impl_1/             # Implementation results
│       └── impl_1/led_blink.bit  # Generated bitstream
```

---

## Quick Start

### 1. Create the Vivado project

```bash
"C:\Xilinx\Vivado\2023.2\bin\vivado.bat" -mode batch -source create_project.tcl
```

This creates `led_blink_PynqZ2/led_blink_PynqZ2.xpr`.

### 2. Build (simulate + synthesize + implement + bitstream)

```bash
"C:\Xilinx\Vivado\2023.2\bin\vivado.bat" -mode batch -source build.tcl
```

The build runs four stages sequentially:

1. **Simulation** — behavioral testbench (`led_blink_tb.v`)
2. **Synthesis** → `synth_1`
3. **Implementation** → `impl_1` (timing closure, DRC)
4. **Bitstream generation** → `led_blink.bit` (~4 MB)

### 3. Program the board

Choose **one** of the methods below.

---

## Programming Methods

### Method A: USB (Open Hardware Manager)

1. Connect the PYNQ-Z2 via **USB cable** to the host PC.
2. Power on the board and press the **BOOT** button, then release.
3. Run the program script:
   ```bash
   "C:\Xilinx\Vivado\2023.2\bin\vivado.bat" -mode batch -source program.tcl
   ```
4. The board's LEDs should start blinking.

> **Note:** This method requires `hw_server` to detect the board on the USB JTAG chain. Verify with
> `open_hw_manager → connect_hw_server → get_hw_targets`.

---

### Method B: Over SSH (PYNQ Overlay Remote Load)

The PYNQ-Z2 is a single-board computer with an embedded Linux system. You can load the bitstream
from the board's Processing System (PS) via the network.

**Requirements:**

- PYNQ-Z2 on the same network: `ssh xilinx@192.168.1.102` (password: `xilinx`)
- Python 3.10+ with `paramiko` and `scp` installed:
  ```bash
  pip install paramiko scp
  ```

**Steps:**

1. Edit `load_bitstream.py` to match your bitstream path and board IP.
2. Run:
   ```bash
   python load_bitstream.py
   ```

**What the script does:**

| Step | Action |
|---|---|
| 1 | SCP uploads `led_blink.bit` to `/home/xilinx/` on the board |
| 2 | Writes a small Python load script to `/home/xilinx/load_led.py` on the board |
| 3 | SSH executes the load script via `sudo` with the PYNQ virtual environment sourced |
| 4 | The `pynq.Bitstream` class downloads the bitstream into the FPGA fabric |

**Key detail — why `Bitstream` and not `Overlay`:**

- `Overlay` requires a `.hwh` (Hardware Handoff) file that describes the design's IP.
- Our quick build didn't generate an HWH file, so `Overlay` fails with *"Unable to find metadata for bitstream".*
- `Bitstream` downloads the raw bitstream directly without needing metadata.

**Environment requirements on the board:**

- The PYNQ virtual environment at `/usr/local/share/pynq-venv/` must be activated.
- The XRT environment variable must be set: `export XILINX_XRT=/usr`.
- The command runs as **root** via `sudo -S` with the password piped from `echo`.

```bash
# Equivalent of what load_bitstream.py does on the board:
echo 'xilinx' | sudo -S bash -c '
    source /etc/profile.d/pynq_venv.sh
    source /etc/profile.d/xrt_setup.sh
    python3 /home/xilinx/load_led.py
'
```

---

## Verilog Design

### `led_blink.v`

The design uses a 27-bit counter driven by the 125 MHz system clock. When the counter reaches
`COUNT_MAX` (default 62,500,000 = 125 MHz / 2), it toggles the LED output state.

- **Counter width:** 27 bits (max count = 2²⁷ ≈ 134M)
- **COUNT_MAX:** 62,500,000 — produces ~500 ms per phase, ~1 second full oscillation period
- **Reset:** active-high, clears counter and toggles to OFF state
- **LED output:** all 4 LEDs are driven equally (ON during high phase, OFF during low phase)

At 125 MHz, the theoretical period is:

```
125,000,000 Hz / 2 = 62,500,000 cycles
62,500,000 / 125,000,000 = 0.5 seconds per phase
Full period = 1.0 second
```

---

### `led_blink.xdc`

Pin constraints map the design ports to the PYNQ-Z2 physical pins:

```tcl
# Clock: 125 MHz system clock on pin H16
set_property PACKAGE_PIN H16 [get_ports clk]
set_property IOSTANDARD LVCMOS33 [get_ports clk]
create_clock -add -name sys_clk -period 8.0 -waveform {0 4} [get_ports clk]

# Reset: push button btn[0] on pin D19
set_property PACKAGE_PIN D19 [get_ports rst]
set_property IOSTANDARD LVCMOS33 [get_ports rst]

# LEDs: four user LEDs on pins R14, P14, N16, M14
set_property PACKAGE_PIN R14 [get_ports {leds[0]}]
set_property PACKAGE_PIN P14 [get_ports {leds[1]}]
set_property PACKAGE_PIN N16 [get_ports {leds[2]}]
set_property PACKAGE_PIN M14 [get_ports {leds[3]}]
```

All pins use **LVCMOS33** I/O standard.

---

### `led_blink_tb.v`

The testbench instantiates the DUT and provides:

- **Clock:** 8 ns period (125 MHz), using `forever #4 clk = ~clk`
- **Reset:** asserted for 100 ns, then deasserted
- **Run duration:** 2 seconds of simulation time
- **Monitoring:** dumps `clk`, `rst`, and `leds` states over time

---

## Troubleshooting

### "No Devices Found, is the XRT environment sourced?"

The `pynq.Bitstream` class requires `XILINX_XRT=/usr` in the environment. Ensure the XRT script
is sourced:

```bash
source /etc/profile.d/xrt_setup.sh
```

### "Unable to find metadata for bitstream"

The `.hwh` file wasn't generated. Use `pynq.Bitstream` instead of `pynq.Overlay`:

```python
from pynq import Bitstream
bl = Bitstream("/path/to/design.bit")
bl.download()
```

### "Permission denied" on `fpga_manager`

The FPGA manager node is owned by root. Use `sudo`:

```bash
echo 'xilinx' | sudo -S cat design.bin > /sys/class/fpga_manager/fpga0/firmware
```

### `sudo: a terminal is required to read the password`

Use the `-S` flag to read the password from stdin:

```bash
echo 'xilinx' | sudo -S <command>
```

### `PipeTimeout` / hang on `stdout.read()`

The bitstream download over SSH takes time. Read output in small chunks with a short recv timeout:

```python
for _ in range(1800):  # up to ~6 min
    try:
        chunk = stdout.channel.recv(4096).decode()
        if chunk:
            print(chunk, end="")
    except socket.timeout:
        break
```

---

## References

- PYNQ-Z2: [pynq.io](https://pynq.io/)
- PYNQ Docs: [pynq.readthedocs.io](https://pynq.readthedocs.io/)
- PYNQ Overlay/Bitstream: [Loading an Overlay](https://pynq.readthedocs.io/en/latest/pynq_overlays/loading_an_overlay.html)
- Remote Device: [PYNQ Remote](https://pynq.readthedocs.io/en/latest/pynq_remote/remote_device.html)
- Vivado TCL Batch: [Vivado User Guide UG892](https://docs.amd.com/r/en-USug892-vivado-tcl-commands)
