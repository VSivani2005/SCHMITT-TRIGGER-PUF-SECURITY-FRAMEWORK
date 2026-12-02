`timescale 1ns / 1ps
//==============================================================================
// pin_mux.v -- 'MUX' block of Fig. 3.
// Routes ST_out,i (= the value read on PIN_in,i through its input buffer) to
// PIN_SELECTED, under CHANNEL_SELECT[4:0]. Purely combinational: it sits
// inside the analog oscillation loop, so it must not be registered.
// Vivado builds it from LUT6 + MUXF7 + MUXF8 (the paper reports 5 F7 and
// 2 F8 muxes, consistent with a 30:1 mux).
//
// Note on "initialising the Schmitt triggers": 7-series FPGAs have no HDL
// attribute that enables or configures input hysteresis. Declaring the pin as
// an ordinary LVCMOS33 input is all there is; the paper relies on the
// hysteresis of that receiver. Use the host 'diag' command to measure it.
//==============================================================================
module pin_mux #(
    parameter integer N_PINS = 30
)(
    input  wire [N_PINS-1:0] ST_OUT,
    input  wire [4:0]        CHANNEL_SELECT,
    output wire              PIN_SELECTED
);
    assign PIN_SELECTED = (CHANNEL_SELECT < N_PINS) ? ST_OUT[CHANNEL_SELECT] : 1'b0;
endmodule
