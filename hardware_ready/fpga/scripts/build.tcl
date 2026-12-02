# =============================================================================
# build.tcl -- reproducible non-project Vivado build
#   vivado -mode batch -source fpga/scripts/build.tcl
# Outputs in build/: puf_top.bit, utilization/timing/CDC reports.
# Compare build/utilization.rpt with the paper: 156 LUTs, 210 registers,
# 5 F7 muxes, 2 F8 muxes (ours is larger because of the diagnostic commands,
# the T_HIGH register, the 4-phase handshake and the LED logic).
# =============================================================================
set root [file normalize [file join [file dirname [info script]] ..]]
set out  [file join $root build]
set part xc7a35tcpg236-1
file mkdir $out

read_verilog [glob [file join $root rtl *.v]]
read_xdc     [file join $root constraints basys3_puf.xdc]

synth_design -top puf_top -part $part
opt_design
place_design
phys_opt_design
route_design

report_utilization    -file [file join $out utilization.rpt]
report_timing_summary -file [file join $out timing_summary.rpt]
report_cdc            -file [file join $out cdc.rpt]
report_methodology    -file [file join $out methodology.rpt]
report_drc            -file [file join $out drc.rpt]

write_bitstream -force [file join $out puf_top.bit]
puts "Bitstream: [file join $out puf_top.bit]"
