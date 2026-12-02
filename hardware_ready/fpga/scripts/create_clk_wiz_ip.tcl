# =============================================================================
# create_clk_wiz_ip.tcl -- OPTIONAL. Only if you want the literal Xilinx
# Clocking Wizard IP the paper mentions instead of the MMCME2_BASE primitive
# in rtl/clock_wizard.v (the hardware is identical).
#
# Usage inside a Vivado project for part xc7a35tcpg236-1:
#   source scripts/create_clk_wiz_ip.tcl
#   then add  `define USE_CLK_WIZ_IP  (Settings > General > Verilog options)
#   and replace the set_clock_groups line in the XDC with:
#     set_clock_groups -asynchronous \
#       -group [get_clocks -of_objects [get_pins u_clkwiz/u_ip/clk_out1]] \
#       -group [get_clocks -of_objects [get_pins u_clkwiz/u_ip/clk_out2]]
# =============================================================================
create_ip -name clk_wiz -vendor xilinx.com -library ip -module_name clk_wiz_0
set_property -dict [list \
    CONFIG.PRIM_IN_FREQ {100.000} \
    CONFIG.CLKOUT1_REQUESTED_OUT_FREQ {100.000} \
    CONFIG.CLKOUT2_USED {true} \
    CONFIG.CLKOUT2_REQUESTED_OUT_FREQ {10.000} \
    CONFIG.USE_LOCKED {true} \
    CONFIG.USE_RESET {true} \
    CONFIG.RESET_TYPE {ACTIVE_HIGH} \
] [get_ips clk_wiz_0]
generate_target all [get_ips clk_wiz_0]
