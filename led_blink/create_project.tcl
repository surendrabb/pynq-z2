##################################################################
# Vivado project TCL script for LED Blink on PYNQ-Z2
# XADC reference clock: 125 MHz
# Part: xc7z020clg400-1 (PYNQ-Z2)
# Usage: vivado -mode batch -source create_project.tcl
#        or: run inside Vivado GUI: File > Run Tcl Script
##################################################################

# Get the directory where this script lives
set proj_dir [file dirname [info script]]

# Create the project (board files not needed when using -part directly)
create_project -force led_blink_PynqZ2 $proj_dir/led_blink_PynqZ2 -part xc7z020clg400-1

# Note: create_project auto-creates sources_1, sim_1, constrs_1 filesets.
# We add files directly to them; no need to create them again.

# Add Verilog source to sources_1
add_files -fileset sources_1 -norecurse $proj_dir/led_blink.v

# Add testbench to sim_1
add_files -fileset sim_1 -norecurse $proj_dir/led_blink_tb.v

# Add constraints to constrs_1
add_files -fileset constrs_1 -norecurse $proj_dir/led_blink.xdc

# Set top modules
set_property top led_blink [get_filesets sources_1]
set_property top tb_led_blink [get_filesets sim_1]

# Add IP repo path
set_property ip_repo_paths $proj_dir/ip_repo [current_project]
update_ip_catalog

puts "=== Project 'led_blink_PynqZ2' created successfully ==="
puts "Source files: led_blink.v (sources_1)"
puts "Constraints:  led_blink.xdc (constrs_1)"
puts "Testbench:    led_blink_tb.v (sim_1)"
puts ""
puts "Next steps:"
puts "  To simulate:   launch_simulation"
puts "  To build:      launch_runs synth_1 && launch_runs impl_1 -to_step write_bitstream"
puts "  To program:    start_gui, then Open Hardware Manager"
puts ""
puts "To open the GUI with this project already loaded:"
puts "  vivado $proj_dir/led_blink_PynqZ2/led_blink_PynqZ2.xpr"
puts ""
puts "To program the board (after bitstream generation):"
puts "  1. Connect PYNQ-Z2 via USB cable"
puts "  2. Press boot button and release"
puts "  3. Vivado > Open Hardware Manager > Open target > Auto connect"
puts "  4. Program device"
