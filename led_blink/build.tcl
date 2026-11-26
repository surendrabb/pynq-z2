##################################################################
# LED Blink Build Script for PYNQ-Z2
# Runs simulation, synthesis, and bitstream generation
##################################################################

set proj_dir [file dirname [info script]]

# Open existing project
open_project $proj_dir/led_blink_PynqZ2/led_blink_PynqZ2.xpr

# Set top modules (fileset names: sources_1, sim_1, constrs_1)
set_property top led_blink [get_filesets sources_1]
set_property top tb_led_blink [get_filesets sim_1]

# Add source files to sim_1 fileset (DUT + TB)
add_files -fileset sim_1 -norecurse $proj_dir/led_blink.v $proj_dir/led_blink_tb.v

puts "=== Step 1: Simulation ==="
launch_simulation
puts "=== Simulation done ==="

puts "=== Step 2: Synthesis ==="
reset_run synth_1
launch_runs synth_1 -jobs 4
wait_on_run synth_1
puts "=== Synthesis done ==="

puts "=== Step 3: Implementation ==="
reset_run impl_1
launch_runs impl_1 -jobs 4
wait_on_run impl_1
puts "=== Implementation done ==="

puts "=== Step 4: Bitstream ==="
open_run impl_1
set bitstream_path $proj_dir/led_blink_PynqZ2/led_blink_PynqZ2.runs/impl_1/led_blink.bit
write_bitstream -force $bitstream_path
puts "=== Bitstream written to: $bitstream_path ==="

puts "=== BUILD COMPLETE ==="
puts "Program the board with: $bitstream_path"

puts "=== Build Complete ==="
puts "Bitstream location: $bitstream_path"
puts "=== Program the board: ==="
puts "  1. Connect PYNQ-Z2 via USB cable to PC"
puts "  2. Press BOOT button on board, then release"
puts "  3. Vivado: Open Hardware Manager -> Open Target -> Auto connect"
puts "  4. Right-click device -> Program device -> Select: $bitstream_path"
