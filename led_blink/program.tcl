##################################################################
# Program PYNQ-Z2 with LED blink bitstream
##################################################################

# Open Hardware Manager
open_hw_manager

# Connect to hardware server (local)
connect_hw_server -url localhost

# Get the target device
set hw_target [get_hw_targets]
if { [llength $hw_target] == 0 } {
    puts "ERROR: No hardware target found. Make sure PYNQ-Z2 is connected and in BOOT mode."
    exit 1
}

open_hw_target

# Program the device with the bitstream
set bitstream C:/pynq/all_projects/led_blink_PynqZ2/led_blink_PynqZ2/led_blink_PynqZ2.runs/impl_1/led_blink.bit
program_hw_devices [get_hw_devices fc_1]
refresh_hw_device -update_hw_probes false [get_hw_devices fc_1]

puts "Programming complete. LEDs should be blinking."
