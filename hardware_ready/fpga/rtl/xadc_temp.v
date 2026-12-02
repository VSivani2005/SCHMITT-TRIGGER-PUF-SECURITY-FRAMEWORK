`timescale 1ns / 1ps
//==============================================================================
// xadc_temp.v -- on-die temperature from the Artix-7 XADC (added in v3).
//
// Used to log the actual die temperature next to every acquisition (the
// reliability and robustness experiments need it; the paper used a chamber
// set-point). XADC runs in its default sequencer mode, which continuously
// converts the on-chip sensors; this block reads the temperature status
// register (DRP address 0x00) every ~0.1 ms.
//   T(degC) = raw12 * 503.975 / 4096 - 273.15        (UG480)
// DCLK = CLK_10MHz, ADCCLK = DCLK / 4 = 2.5 MHz (legal range 1-26 MHz).
//
// `define NO_XADC (or BEHAV_CLK for simulation) replaces the primitive with
// a constant (raw = 0x9A0 ~ 30 degC) if the XADC instance causes trouble.
//==============================================================================
module xadc_temp (
    input  wire        clk,        // CLK_10MHz
    input  wire        rst,
    output reg  [11:0] temp_raw
);
`ifdef BEHAV_CLK
    `define XADC_STUB
`endif
`ifdef NO_XADC
    `define XADC_STUB
`endif

`ifdef XADC_STUB
    always @(posedge clk) temp_raw <= 12'h9A0;
`else
    reg         den;
    reg  [9:0]  tick;
    wire        drdy;
    wire [15:0] dout;

    XADC #(
        .INIT_40(16'h0000),         // no averaging on the user channel
        .INIT_41(16'h0F0F),         // SEQ = 0000 (default mode), alarms off
        .INIT_42(16'h0400),         // DCLK divider = 4
        .SIM_DEVICE("7SERIES")
    ) u_xadc (
        .DCLK(clk), .RESET(rst),
        .DADDR(7'h00), .DEN(den), .DWE(1'b0), .DI(16'h0000),
        .DO(dout), .DRDY(drdy),
        .VP(1'b0), .VN(1'b0), .VAUXP(16'h0000), .VAUXN(16'h0000),
        .CONVST(1'b0), .CONVSTCLK(1'b0),
        .ALM(), .OT(), .BUSY(), .CHANNEL(), .EOC(), .EOS(),
        .JTAGBUSY(), .JTAGLOCKED(), .JTAGMODIFIED(), .MUXADDR()
    );

    always @(posedge clk) begin
        if (rst) begin
            tick <= 10'd0; den <= 1'b0; temp_raw <= 12'd0;
        end else begin
            den  <= 1'b0;
            tick <= tick + 10'd1;
            if (tick == 10'd0) den <= 1'b1;          // one read per 1024 clocks
            if (drdy) temp_raw <= dout[15:4];
        end
    end
`endif
endmodule
