## PYNQ-Z2 LED Blink Project - Constraints File
## PYNQ-Z2 is a Xilinx Zynq-7000 board

## Clock: 125 MHz on pin H16 (sysclk)
set_property PACKAGE_PIN H16 [get_ports clk]
set_property IOSTANDARD LVCMOS33 [get_ports clk]
create_clock -add -name sys_clk -period 8.0 -waveform {0 4} [get_ports clk]

## Resets: Reset button btn[0] - Active high reset using the push button
set_property PACKAGE_PIN D19 [get_ports rst]
set_property IOSTANDARD LVCMOS33 [get_ports rst]

## LEDs: PYNQ-Z2 has 4 user-accessible LEDs (led[0] to led[3])
set_property PACKAGE_PIN R14 [get_ports {leds[0]}]
set_property IOSTANDARD LVCMOS33 [get_ports {leds[0]}]

set_property PACKAGE_PIN P14 [get_ports {leds[1]}]
set_property IOSTANDARD LVCMOS33 [get_ports {leds[1]}]

set_property PACKAGE_PIN N16 [get_ports {leds[2]}]
set_property IOSTANDARD LVCMOS33 [get_ports {leds[2]}]

set_property PACKAGE_PIN M14 [get_ports {leds[3]}]
set_property IOSTANDARD LVCMOS33 [get_ports {leds[3]}]
