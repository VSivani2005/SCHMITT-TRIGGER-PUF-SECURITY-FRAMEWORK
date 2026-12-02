`timescale 1ns / 1ps
//==============================================================================
// uart_rx.v -- 'UART RX' block of Fig. 3. 8N1, clocked by CLK_10MHz.
// 115200 baud (bit time read from the paper's Fig. 6: ~87 us per byte).
// CLKS_PER_BIT = 10 MHz / 115200 = 86.8 -> 87  (baud error -0.22 %).
// Each bit is sampled once at its centre; a 16x oversampler would need
// 10e6/(16*115200) = 5.4 clocks/tick and would round badly at 10 MHz.
//==============================================================================
module uart_rx #(
    parameter integer CLKS_PER_BIT = 87
)(
    input  wire       clk,
    input  wire       rst,
    input  wire       UART_RX,          // serial in, idles high
    output reg  [7:0] UART_RX_DATA,
    output reg        UART_RX_DV        // 1-cycle strobe
);
    localparam integer CW = $clog2(CLKS_PER_BIT + 1);

    (* ASYNC_REG = "TRUE" *) reg rx_m = 1'b1, rx_s = 1'b1;
    always @(posedge clk) begin
        rx_m <= UART_RX;
        rx_s <= rx_m;
    end

    localparam S_IDLE = 2'd0, S_START = 2'd1, S_DATA = 2'd2, S_STOP = 2'd3;
    reg [1:0]    state;
    reg [CW-1:0] cnt;
    reg [2:0]    bit_idx;
    reg [7:0]    sh;

    always @(posedge clk) begin
        if (rst) begin
            state        <= S_IDLE;
            cnt          <= 0;
            bit_idx      <= 3'd0;
            UART_RX_DV   <= 1'b0;
            UART_RX_DATA <= 8'd0;
        end else begin
            UART_RX_DV <= 1'b0;
            case (state)
            S_IDLE: begin
                cnt <= 0;
                if (!rx_s) state <= S_START;
            end
            S_START: begin                       // go to the middle of the start bit
                if (cnt == (CLKS_PER_BIT-1)/2) begin
                    cnt <= 0;
                    state <= rx_s ? S_IDLE : S_DATA;   // reject glitches
                    bit_idx <= 3'd0;
                end else cnt <= cnt + 1'b1;
            end
            S_DATA: begin
                if (cnt == CLKS_PER_BIT-1) begin
                    cnt <= 0;
                    sh  <= {rx_s, sh[7:1]};        // LSB first
                    if (bit_idx == 3'd7) state <= S_STOP;
                    else bit_idx <= bit_idx + 3'd1;
                end else cnt <= cnt + 1'b1;
            end
            S_STOP: begin
                if (cnt == CLKS_PER_BIT-1) begin
                    cnt <= 0;
                    state <= S_IDLE;
                    if (rx_s) begin                  // valid stop bit
                        UART_RX_DATA <= sh;
                        UART_RX_DV   <= 1'b1;
                    end
                end else cnt <= cnt + 1'b1;
            end
            endcase
        end
    end
endmodule
