`timescale 1ns / 1ps
//==============================================================================
// reset_sync.v -- asynchronous assert, synchronous de-assert reset
// One instance per clock domain (CLK_100MHz, CLK_10MHz).
//==============================================================================
module reset_sync (
    input  wire clk,
    input  wire arst,   // asynchronous, active high (button OR not-locked)
    output wire rst     // synchronous to clk, active high
);
    (* ASYNC_REG = "TRUE" *) reg [2:0] r = 3'b111;
    always @(posedge clk or posedge arst)
        if (arst) r <= 3'b111;
        else      r <= {r[1:0], 1'b0};
    assign rst = r[2];
endmodule
