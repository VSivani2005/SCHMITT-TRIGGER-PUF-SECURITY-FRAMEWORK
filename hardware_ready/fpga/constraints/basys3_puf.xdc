## =============================================================================
## basys3_puf.xdc -- Schmitt-trigger GPIO PUF, Digilent Basys 3 (XC7A35T-1CPG236C)
##
## N = 30 inputs, as in the paper. The Basys 3 brings exactly 32 general I/O out
## to headers (JA, JB, JC, JXADC x 8 signals). The paper's Fig. 2 shows
## perfboards on all four headers, so the authors used JXADC too:
##   PIN_in,0..7   = JA     PIN_in,8..15  = JB     PIN_in,16..23 = JC
##   PIN_in,24..29 = JXADC1,2,3,4,7,8
##   PIN_OUT       = JXADC9            JXADC10 = spare (leave unconnected)
## Pmod pin numbering: top row 1-4 signals, 5 GND, 6 VCC; bottom row 7-10
## signals, 11 GND, 12 VCC. NEVER connect pins 5/6/11/12 to the Vx bus.
## =============================================================================

## ---------------- clock / reset / UART --------------------------------------
set_property -dict {PACKAGE_PIN W5  IOSTANDARD LVCMOS33} [get_ports clk]
create_clock -period 10.000 -name sys_clk_pin -waveform {0.000 5.000} [get_ports clk]

set_property -dict {PACKAGE_PIN U18 IOSTANDARD LVCMOS33} [get_ports btnC]
set_property -dict {PACKAGE_PIN B18 IOSTANDARD LVCMOS33} [get_ports RsRx]
set_property -dict {PACKAGE_PIN A18 IOSTANDARD LVCMOS33} [get_ports RsTx]

## ---------------- PIN_in,0..7  -> Pmod JA -----------------------------------
set_property PACKAGE_PIN J1  [get_ports {pin_in[0]}]
set_property PACKAGE_PIN L2  [get_ports {pin_in[1]}]
set_property PACKAGE_PIN J2  [get_ports {pin_in[2]}]
set_property PACKAGE_PIN G2  [get_ports {pin_in[3]}]
set_property PACKAGE_PIN H1  [get_ports {pin_in[4]}]
set_property PACKAGE_PIN K2  [get_ports {pin_in[5]}]
set_property PACKAGE_PIN H2  [get_ports {pin_in[6]}]
set_property PACKAGE_PIN G3  [get_ports {pin_in[7]}]

## ---------------- PIN_in,8..15 -> Pmod JB -----------------------------------
set_property PACKAGE_PIN A14 [get_ports {pin_in[8]}]
set_property PACKAGE_PIN A16 [get_ports {pin_in[9]}]
set_property PACKAGE_PIN B15 [get_ports {pin_in[10]}]
set_property PACKAGE_PIN B16 [get_ports {pin_in[11]}]
set_property PACKAGE_PIN A15 [get_ports {pin_in[12]}]
set_property PACKAGE_PIN A17 [get_ports {pin_in[13]}]
set_property PACKAGE_PIN C15 [get_ports {pin_in[14]}]
set_property PACKAGE_PIN C16 [get_ports {pin_in[15]}]

## ---------------- PIN_in,16..23 -> Pmod JC ----------------------------------
set_property PACKAGE_PIN K17 [get_ports {pin_in[16]}]
set_property PACKAGE_PIN M18 [get_ports {pin_in[17]}]
set_property PACKAGE_PIN N17 [get_ports {pin_in[18]}]
set_property PACKAGE_PIN P18 [get_ports {pin_in[19]}]
set_property PACKAGE_PIN L17 [get_ports {pin_in[20]}]
set_property PACKAGE_PIN M19 [get_ports {pin_in[21]}]
set_property PACKAGE_PIN P17 [get_ports {pin_in[22]}]
set_property PACKAGE_PIN R18 [get_ports {pin_in[23]}]

## ---------------- PIN_in,24..29 -> Pmod JXADC (used as plain digital I/O) ---
set_property PACKAGE_PIN J3  [get_ports {pin_in[24]}]
set_property PACKAGE_PIN L3  [get_ports {pin_in[25]}]
set_property PACKAGE_PIN M2  [get_ports {pin_in[26]}]
set_property PACKAGE_PIN N2  [get_ports {pin_in[27]}]
set_property PACKAGE_PIN K3  [get_ports {pin_in[28]}]
set_property PACKAGE_PIN M3  [get_ports {pin_in[29]}]

set_property IOSTANDARD LVCMOS33 [get_ports {pin_in[*]}]
## No internal pull resistors on the PUF inputs: Vx must be set only by R and C.
set_property PULLTYPE NONE [get_ports {pin_in[*]}]

## ---------------- PIN_OUT -> JXADC9 ------------------------------------------
set_property -dict {PACKAGE_PIN M1 IOSTANDARD LVCMOS33 DRIVE 12 SLEW SLOW} [get_ports pin_out]

## ---------------- LEDs --------------------------------------------------------
set_property PACKAGE_PIN U16 [get_ports {led[0]}]
set_property PACKAGE_PIN E19 [get_ports {led[1]}]
set_property PACKAGE_PIN U19 [get_ports {led[2]}]
set_property PACKAGE_PIN V19 [get_ports {led[3]}]
set_property PACKAGE_PIN W18 [get_ports {led[4]}]
set_property PACKAGE_PIN U15 [get_ports {led[5]}]
set_property PACKAGE_PIN U14 [get_ports {led[6]}]
set_property PACKAGE_PIN V14 [get_ports {led[7]}]
set_property PACKAGE_PIN V13 [get_ports {led[8]}]
set_property PACKAGE_PIN V3  [get_ports {led[9]}]
set_property PACKAGE_PIN W3  [get_ports {led[10]}]
set_property PACKAGE_PIN U3  [get_ports {led[11]}]
set_property PACKAGE_PIN P3  [get_ports {led[12]}]
set_property PACKAGE_PIN N3  [get_ports {led[13]}]
set_property PACKAGE_PIN P1  [get_ports {led[14]}]
set_property PACKAGE_PIN L1  [get_ports {led[15]}]
set_property IOSTANDARD LVCMOS33 [get_ports {led[*]}]

## ---------------- timing -------------------------------------------------------
## CLK_100MHz and CLK_10MHz both come from the MMCM. Every crossing between them
## goes through a 2-FF synchroniser (REQ/ACK) or is quasi-static data that is
## only read after the handshake, so the two domains are declared asynchronous.
set_clock_groups -asynchronous \
    -group [get_clocks -of_objects [get_pins u_clkwiz/u_mmcm/CLKOUT0]] \
    -group [get_clocks -of_objects [get_pins u_clkwiz/u_mmcm/CLKOUT1]]

## The oscillator loop PIN_in -> MUX -> PIN_OUT closes off-chip through R-C and
## is intentionally asynchronous; the other I/O are asynchronous to the clocks.
set_false_path -from [get_ports {pin_in[*]}]
set_false_path -to   [get_ports pin_out]
set_false_path -from [get_ports btnC]
set_false_path -from [get_ports RsRx]
set_false_path -to   [get_ports RsTx]
set_false_path -to   [get_ports {led[*]}]

## ---------------- configuration --------------------------------------------------
set_property CFGBVS VCCO [current_design]
set_property CONFIG_VOLTAGE 3.3 [current_design]
set_property BITSTREAM.GENERAL.COMPRESS TRUE [current_design]
