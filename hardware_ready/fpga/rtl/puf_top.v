`timescale 1ns / 1ps
//==============================================================================
// puf_top.v -- top level, structure of Fig. 3 of
//   M. Grossi, M. Omana, C. Metra, A. Acquaviva, "Novel Physical Unclonable
//   Function Implementation for Microcontrollers and Field Programmable Gate
//   Arrays," IEEE Access, vol. 13, pp. 55970-55983, 2025.
//
// Board : Digilent Basys 3, XC7A35T-1CPG236C (same as the paper)
// N = 30 Schmitt-trigger inputs PIN_in,0..29 shorted together to Vx,
//      external R = 22 kOhm (PIN_OUT -> Vx), C = 1 nF (Vx -> GND).
//      Pin map in constraints/basys3_puf.xdc and docs/HARDWARE.md.
//
// Clock domains: CLK_100MHz (period counter), CLK_10MHz (UART 115200 8N1).
//
// LEDs (status only):
//   led[4:0]  CHANNEL_SELECT          led[5]  REQ_MEAS
//   led[6]    last measurement timed out (dead channel)
//   led[7]    UART byte received (stretched)
//   led[8]    MMCM locked             led[9]  PIN_OUT (dim glow = oscillating)
//   led[15]   heartbeat (~0.6 Hz)     others  off
//==============================================================================
module puf_top #(
    parameter integer N_PINS       = 30,
    parameter integer CLKS_PER_BIT = 87,          // 10 MHz / 115200
    parameter [23:0]  MEAS_TIMEOUT = 24'hFFFFFE,
    parameter integer CONN_SETTLE  = 100_000,
    parameter integer ARG_TIMEOUT  = 100_000
)(
    input  wire              clk,       // CLK_IN, W5, 100 MHz
    input  wire              btnC,      // reset, U18
    input  wire              RsRx,      // UART_RX (PC -> FPGA), B18
    output wire              RsTx,      // UART_TX (FPGA -> PC), A18
    input  wire [N_PINS-1:0] pin_in,    // PIN_in,0 .. PIN_in,29
    output wire              pin_out,   // PIN_OUT
    output wire [15:0]       led
);
    // ------------------------------------------------------------ clocks
    wire CLK_100MHz, CLK_10MHz, locked;
    clock_wizard u_clkwiz (
        .clk_in    (clk),
        .reset     (btnC),
        .clk_100mhz(CLK_100MHz),
        .clk_10mhz (CLK_10MHz),
        .locked    (locked)
    );

    wire arst = btnC | ~locked;
    wire rst_100, rst_10;
    reset_sync u_rs100 (.clk(CLK_100MHz), .arst(arst), .rst(rst_100));
    reset_sync u_rs10  (.clk(CLK_10MHz),  .arst(arst), .rst(rst_10));

    // ------------------------------------------------------------ UART RX
    wire [7:0] UART_RX_DATA;
    wire       UART_RX_DV;
    uart_rx #(.CLKS_PER_BIT(CLKS_PER_BIT)) u_uart_rx (
        .clk(CLK_10MHz), .rst(rst_10), .UART_RX(RsRx),
        .UART_RX_DATA(UART_RX_DATA), .UART_RX_DV(UART_RX_DV)
    );

    // ------------------------------------------------------------ UART TX
    wire [7:0] UART_TX_DATA;
    wire       UART_TX_DV, UART_TX_DONE, UART_TX_BUSY;
    uart_tx #(.CLKS_PER_BIT(CLKS_PER_BIT)) u_uart_tx (
        .clk(CLK_10MHz), .rst(rst_10),
        .UART_TX_DATA(UART_TX_DATA), .UART_TX_DV(UART_TX_DV),
        .UART_TX(RsTx), .UART_TX_BUSY(UART_TX_BUSY), .UART_TX_DONE(UART_TX_DONE)
    );

    // ------------------------------------------------------------ MUX
    wire [4:0] CHANNEL_SELECT;
    wire       PIN_SELECTED;
    pin_mux #(.N_PINS(N_PINS)) u_mux (
        .ST_OUT(pin_in), .CHANNEL_SELECT(CHANNEL_SELECT), .PIN_SELECTED(PIN_SELECTED)
    );

    // ------------------------------------------------------------ PERIOD MEASUREMENT
    wire        REQ_MEAS, ACK_MEAS, TIMEOUT_FLAG;
    wire [1:0]  OP;
    wire [23:0] DATA_OUT, T_HIGH;
    wire [31:0] CONN_HI, CONN_LO;
    wire [4:0]  meas_status;
    wire        PIN_OUT;

    period_measurement #(
        .N_PINS(N_PINS), .TIMEOUT(MEAS_TIMEOUT), .SETTLE_CYC(CONN_SETTLE)
    ) u_meas (
        .clk(CLK_100MHz), .rst(rst_100),
        .REQ_MEAS(REQ_MEAS), .OP(OP),
        .PIN_SELECTED(PIN_SELECTED), .ST_OUT(pin_in), .PIN_OUT(PIN_OUT),
        .ACK_MEAS(ACK_MEAS), .DATA_OUT(DATA_OUT), .T_HIGH(T_HIGH),
        .CONN_HI(CONN_HI), .CONN_LO(CONN_LO), .TIMEOUT_FLAG(TIMEOUT_FLAG),
        .status(meas_status)
    );
    assign pin_out = PIN_OUT;

    // ------------------------------------------------------------ die temperature [v3]
    wire [11:0] TEMP_RAW;
    xadc_temp u_xadc (.clk(CLK_10MHz), .rst(rst_10), .temp_raw(TEMP_RAW));

    // ------------------------------------------------------------ UART CONTROLLER
    wire err_led;
    uart_controller #(.N_PINS(N_PINS), .ARG_TIMEOUT(ARG_TIMEOUT)) u_ctrl (
        .clk(CLK_10MHz), .rst(rst_10),
        .UART_RX_DATA(UART_RX_DATA), .UART_RX_DV(UART_RX_DV),
        .UART_TX_DATA(UART_TX_DATA), .UART_TX_DV(UART_TX_DV), .UART_TX_DONE(UART_TX_DONE),
        .CHANNEL_SELECT(CHANNEL_SELECT), .REQ_MEAS(REQ_MEAS), .OP(OP),
        .ACK_MEAS(ACK_MEAS), .DATA_OUT(DATA_OUT), .T_HIGH(T_HIGH),
        .CONN_HI(CONN_HI), .CONN_LO(CONN_LO), .TIMEOUT_FLAG(TIMEOUT_FLAG),
        .TEMP_RAW(TEMP_RAW), .err_led(err_led)
    );

    // ------------------------------------------------------------ status LEDs
    reg [23:0] hb = 24'd0;
    reg [19:0] rx_stretch = 20'd0;
    always @(posedge CLK_10MHz) begin
        hb <= hb + 24'd1;
        if (UART_RX_DV)           rx_stretch <= 20'hFFFFF;
        else if (rx_stretch != 0) rx_stretch <= rx_stretch - 20'd1;
    end

    assign led[4:0]   = CHANNEL_SELECT;
    assign led[5]     = REQ_MEAS;
    assign led[6]     = err_led;
    assign led[7]     = (rx_stretch != 0);
    assign led[8]     = locked;
    assign led[9]     = PIN_OUT;
    assign led[14:10] = 5'd0;
    assign led[15]    = hb[23];

endmodule
