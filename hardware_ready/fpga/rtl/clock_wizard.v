`timescale 1ns / 1ps
//==============================================================================
// clock_wizard.v  --  'CLOCK WIZARD' block of Fig. 3
//
// The paper generates CLK_100MHz and CLK_10MHz from the 100 MHz board
// oscillator with Xilinx's Clocking Wizard IP. The Clocking Wizard is only a
// GUI that emits an MMCME2 primitive; this file instantiates that same
// primitive directly (identical hardware, no .xci file to regenerate).
// If you prefer the literal IP, run scripts/create_clk_wiz_ip.tcl and build
// with `define USE_CLK_WIZ_IP.
//
//   VCO   = 100 MHz * 10 / 1 = 1000 MHz  (legal range for -1: 600-1200 MHz)
//   OUT0  = 1000 / 10  = 100 MHz  -> CLK_100MHz (period counter)
//   OUT1  = 1000 / 100 =  10 MHz  -> CLK_10MHz  (UART)
//
// `define BEHAV_CLK selects a behavioural model for open-source simulators.
//==============================================================================
module clock_wizard (
    input  wire clk_in,      // 100 MHz board oscillator (W5)
    input  wire reset,       // asynchronous, active high
    output wire clk_100mhz,
    output wire clk_10mhz,
    output wire locked
);

`ifdef BEHAV_CLK
    // ---------------- simulation model ----------------------------------------
    assign clk_100mhz = clk_in;
    reg [2:0] div = 3'd0;
    reg       c10 = 1'b0;
    always @(posedge clk_in) begin
        if (div == 3'd4) begin div <= 3'd0; c10 <= ~c10; end
        else             div <= div + 3'd1;
    end
    assign clk_10mhz = c10;
    reg [7:0] lk = 8'd0;
    always @(posedge clk_in or posedge reset)
        if (reset)            lk <= 8'd0;
        else if (lk != 8'hFF) lk <= lk + 8'd1;
    assign locked = (lk == 8'hFF);

`elsif USE_CLK_WIZ_IP
    // ---------------- literal Xilinx Clocking Wizard IP -------------------------
    clk_wiz_0 u_ip (
        .clk_in1 (clk_in),
        .reset   (reset),
        .clk_out1(clk_100mhz),
        .clk_out2(clk_10mhz),
        .locked  (locked)
    );

`else
    // ---------------- MMCME2 primitive (what the wizard generates) -------------
    wire clkfb_out, clkfb_buf, clk0_unbuf, clk1_unbuf;

    MMCME2_BASE #(
        .BANDWIDTH         ("OPTIMIZED"),
        .CLKIN1_PERIOD     (10.000),
        .DIVCLK_DIVIDE     (1),
        .CLKFBOUT_MULT_F   (10.000),
        .CLKFBOUT_PHASE    (0.0),
        .CLKOUT0_DIVIDE_F  (10.000),
        .CLKOUT0_DUTY_CYCLE(0.5),
        .CLKOUT0_PHASE     (0.0),
        .CLKOUT1_DIVIDE    (100),
        .CLKOUT1_DUTY_CYCLE(0.5),
        .CLKOUT1_PHASE     (0.0),
        .REF_JITTER1       (0.010),
        .STARTUP_WAIT      ("FALSE")
    ) u_mmcm (
        .CLKIN1   (clk_in),
        .CLKFBIN  (clkfb_buf),
        .CLKFBOUT (clkfb_out),
        .CLKFBOUTB(),
        .CLKOUT0  (clk0_unbuf),
        .CLKOUT0B (),
        .CLKOUT1  (clk1_unbuf),
        .CLKOUT1B (),
        .CLKOUT2  (), .CLKOUT2B(),
        .CLKOUT3  (), .CLKOUT3B(),
        .CLKOUT4  (), .CLKOUT5 (), .CLKOUT6(),
        .LOCKED   (locked),
        .PWRDWN   (1'b0),
        .RST      (reset)
    );

    BUFG u_bufg_fb  (.I(clkfb_out),  .O(clkfb_buf));
    BUFG u_bufg_100 (.I(clk0_unbuf), .O(clk_100mhz));
    BUFG u_bufg_10  (.I(clk1_unbuf), .O(clk_10mhz));
`endif

endmodule
