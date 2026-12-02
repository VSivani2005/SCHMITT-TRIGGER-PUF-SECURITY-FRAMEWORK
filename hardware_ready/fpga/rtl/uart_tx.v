`timescale 1ns / 1ps
//==============================================================================
// uart_tx.v -- 'UART TX' block of Fig. 3. 8N1, CLK_10MHz, 115200 baud.
// UART_TX_DV  : 1-cycle start strobe (ignored while busy)
// UART_TX_DONE: 1-cycle strobe at the end of the stop bit
//==============================================================================
module uart_tx #(
    parameter integer CLKS_PER_BIT = 87
)(
    input  wire       clk,
    input  wire       rst,
    input  wire [7:0] UART_TX_DATA,
    input  wire       UART_TX_DV,
    output reg        UART_TX,
    output reg        UART_TX_BUSY,
    output reg        UART_TX_DONE
);
    localparam integer CW = $clog2(CLKS_PER_BIT + 1);
    localparam S_IDLE = 2'd0, S_START = 2'd1, S_DATA = 2'd2, S_STOP = 2'd3;

    reg [1:0]    state;
    reg [CW-1:0] cnt;
    reg [2:0]    bit_idx;
    reg [7:0]    sh;

    always @(posedge clk) begin
        if (rst) begin
            state        <= S_IDLE;
            UART_TX      <= 1'b1;
            UART_TX_BUSY <= 1'b0;
            UART_TX_DONE <= 1'b0;
            cnt          <= 0;
            bit_idx      <= 3'd0;
        end else begin
            UART_TX_DONE <= 1'b0;
            case (state)
            S_IDLE: begin
                UART_TX <= 1'b1;
                cnt     <= 0;
                if (UART_TX_DV) begin
                    sh           <= UART_TX_DATA;
                    UART_TX_BUSY <= 1'b1;
                    state        <= S_START;
                end
            end
            S_START: begin
                UART_TX <= 1'b0;
                if (cnt == CLKS_PER_BIT-1) begin cnt <= 0; bit_idx <= 3'd0; state <= S_DATA; end
                else cnt <= cnt + 1'b1;
            end
            S_DATA: begin
                UART_TX <= sh[bit_idx];
                if (cnt == CLKS_PER_BIT-1) begin
                    cnt <= 0;
                    if (bit_idx == 3'd7) state <= S_STOP;
                    else bit_idx <= bit_idx + 3'd1;
                end else cnt <= cnt + 1'b1;
            end
            S_STOP: begin
                UART_TX <= 1'b1;
                if (cnt == CLKS_PER_BIT-1) begin
                    cnt          <= 0;
                    UART_TX_BUSY <= 1'b0;
                    UART_TX_DONE <= 1'b1;
                    state        <= S_IDLE;
                end else cnt <= cnt + 1'b1;
            end
            endcase
        end
    end
endmodule
