# =============================================================================
# program.tcl -- load build/puf_top.bit into the Basys 3 over USB-JTAG
#   vivado -mode batch -source scripts/program.tcl
# =============================================================================
set root [file normalize [file join [file dirname [info script]] ..]]
set bit  [file join $root build puf_top.bit]

open_hw_manager
connect_hw_server
open_hw_target
set dev [lindex [get_hw_devices xc7a35t*] 0]
current_hw_device $dev
set_property PROGRAM.FILE $bit $dev
program_hw_devices $dev
puts "Programmed $dev with $bit"
close_hw_manager
