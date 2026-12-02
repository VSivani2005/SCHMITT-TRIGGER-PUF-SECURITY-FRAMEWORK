`timescale 1ns / 1ps
//==============================================================================
// uart_controller.v -- 'UART CONTROLLER' block of Fig. 3, CLK_10MHz domain.
//
// Paper protocol (Sec. III, steps 1-3), reproduced exactly:
//   PC -> FPGA : 0x0A (decimal 10, "start measure"), pin (0..29)
//   FPGA -> PC : DATA_OUT[23:16], DATA_OUT[15:8], DATA_OUT[7:0]
//                (byte order confirmed by Fig. 6: 3188 = 0x000C74 sent as
//                 0, 12, 116 -- MSB first)
//
// Extra commands (not in the paper; for bring-up, debugging and speed):
//   0x01            PING       -> 0xA5, N_PINS, FW_VERSION
//   0x0B            SWEEP      -> N_PINS x 3 bytes (same as 0x0A for pins
//                                0..N-1 in order). Same single-period
//                                measurement, one USB round trip.
//   0x0C pin        MEASURE_HL -> T_HIGH[23:0], DATA_OUT[23:0]  (6 bytes)
//   0x0D            CONNTEST   -> CONN_HI[31:0], CONN_LO[31:0]  (8 bytes)
//   0x02            INFO       -> tick in picoseconds, 32 bit (10000 = 10 ns)   [v3]
//   0x0E            SWEEP_HL   -> N_PINS x 6 bytes (T_HIGH, DATA_OUT per pin)   [v3]
//   0x11            TEMP       -> XADC raw temperature, 2 bytes (12-bit)       [v3]
// Pin >= N_PINS returns 0xFFFFFF without measuring. Unknown command bytes are
// ignored. If the pin byte doesn't arrive within ARG_TIMEOUT the command is
// dropped, so a lost byte can't desynchronise the link permanently.
// Bytes that arrive while a reply is in progress are discarded: the host must
// wait for each reply before sending the next command.
//==============================================================================
module uart_controller #(
    parameter integer N_PINS      = 30,
    parameter [7:0]   FW_VERSION  = 8'h03,
    parameter integer ARG_TIMEOUT = 100_000    // 10 ms @ 10 MHz
)(
    input  wire        clk,                    // CLK_10MHz
    input  wire        rst,
    // UART RX
    input  wire [7:0]  UART_RX_DATA,
    input  wire        UART_RX_DV,
    // UART TX
    output reg  [7:0]  UART_TX_DATA,
    output reg         UART_TX_DV,
    input  wire        UART_TX_DONE,
    // to MUX / PERIOD MEASUREMENT
    output reg  [4:0]  CHANNEL_SELECT,
    output reg         REQ_MEAS,
    output reg  [1:0]  OP,
    // from PERIOD MEASUREMENT (CLK_100MHz domain; stable while ACK is high)
    input  wire        ACK_MEAS,               // async
    input  wire [23:0] DATA_OUT,
    input  wire [23:0] T_HIGH,
    input  wire [31:0] CONN_HI,
    input  wire [31:0] CONN_LO,
    input  wire        TIMEOUT_FLAG,
    input  wire [11:0] TEMP_RAW,               // XADC, CLK_10MHz domain
    // status for LEDs
    output reg         err_led
);
    localparam [7:0] CMD_PING     = 8'h01,
                     CMD_MEASURE  = 8'h0A,     // = 10, the paper's command
                     CMD_SWEEP    = 8'h0B,
                     CMD_MEAS_HL  = 8'h0C,
                     CMD_CONNTEST = 8'h0D,
                     CMD_INFO     = 8'h02,
                     CMD_SWEEP_HL = 8'h0E,
                     CMD_TEMP     = 8'h11;

    localparam [1:0] OP_PERIOD = 2'd0, OP_CONNTEST = 2'd1;

    localparam [3:0] S_IDLE      = 4'd0,  S_WAIT_ARG  = 4'd1,  S_DISPATCH = 4'd2,
                     S_REQ       = 4'd3,  S_WAIT_ACK  = 4'd4,  S_WAIT_REL = 4'd5,
                     S_BUILD     = 4'd6,  S_SEND      = 4'd7,  S_SEND_WAIT= 4'd8,
                     S_SWEEP_GO  = 4'd9,  S_SWEEP_NXT = 4'd10;

    // ---------------------------------------------------------- ACK sync
    (* ASYNC_REG = "TRUE" *) reg ack_m = 1'b0, ack_s = 1'b0;
    always @(posedge clk) begin
        ack_m <= ACK_MEAS;
        ack_s <= ack_m;
    end

    reg [3:0]  state;
    reg [7:0]  cmd;
    reg [7:0]  pin;
    reg [4:0]  sweep_pin;
    reg        in_sweep;
    reg [23:0] arg_timer;

    reg [7:0]  resp [0:7];
    reg [3:0]  resp_len;
    reg [3:0]  resp_idx;

    reg [23:0] lat_data, lat_th;
    reg [31:0] lat_hi, lat_lo;

    integer k;

    always @(posedge clk) begin
        if (rst) begin
            state          <= S_IDLE;
            CHANNEL_SELECT <= 5'd0;
            REQ_MEAS       <= 1'b0;
            OP             <= OP_PERIOD;
            UART_TX_DV     <= 1'b0;
            UART_TX_DATA   <= 8'd0;
            in_sweep       <= 1'b0;
            sweep_pin      <= 5'd0;
            resp_len       <= 4'd0;
            resp_idx       <= 4'd0;
            err_led        <= 1'b0;
            arg_timer      <= 24'd0;
            cmd            <= 8'd0;
            pin            <= 8'd0;
            for (k = 0; k < 8; k = k + 1) resp[k] <= 8'd0;
        end else begin
            UART_TX_DV <= 1'b0;

            case (state)
            // ------------------------------------------------------------
            S_IDLE: if (UART_RX_DV) begin
                cmd <= UART_RX_DATA;
                case (UART_RX_DATA)
                    CMD_PING: begin
                        resp[0] <= 8'hA5; resp[1] <= N_PINS[7:0]; resp[2] <= FW_VERSION;
                        resp_len <= 4'd3; resp_idx <= 4'd0; in_sweep <= 1'b0;
                        state <= S_SEND;
                    end
                    CMD_MEASURE, CMD_MEAS_HL: begin
                        arg_timer <= 24'd0;
                        state     <= S_WAIT_ARG;
                    end
                    CMD_INFO: begin                    // 10 ns tick = 10000 ps
                        resp[0] <= 8'h00; resp[1] <= 8'h00; resp[2] <= 8'h27; resp[3] <= 8'h10;
                        resp_len <= 4'd4; resp_idx <= 4'd0; in_sweep <= 1'b0;
                        state <= S_SEND;
                    end
                    CMD_TEMP: begin
                        resp[0] <= {4'h0, TEMP_RAW[11:8]}; resp[1] <= TEMP_RAW[7:0];
                        resp_len <= 4'd2; resp_idx <= 4'd0; in_sweep <= 1'b0;
                        state <= S_SEND;
                    end
                    CMD_SWEEP, CMD_SWEEP_HL: begin
                        sweep_pin <= 5'd0;
                        in_sweep  <= 1'b1;
                        state     <= S_SWEEP_GO;
                    end
                    CMD_CONNTEST: begin
                        OP       <= OP_CONNTEST;
                        in_sweep <= 1'b0;
                        state    <= S_REQ;
                    end
                    default: ;                         // ignore
                endcase
            end

            S_WAIT_ARG: begin
                if (UART_RX_DV) begin
                    pin   <= UART_RX_DATA;
                    state <= S_DISPATCH;
                end else if (arg_timer == ARG_TIMEOUT) state <= S_IDLE;
                else arg_timer <= arg_timer + 24'd1;
            end

            S_DISPATCH: begin
                in_sweep <= 1'b0;
                if (pin >= N_PINS) begin               // invalid pin: error reply
                    for (k = 0; k < 8; k = k + 1) resp[k] <= 8'hFF;
                    resp_len <= (cmd == CMD_MEAS_HL) ? 4'd6 : 4'd3;
                    resp_idx <= 4'd0;
                    state    <= S_SEND;
                end else begin
                    CHANNEL_SELECT <= pin[4:0];        // Step 2: set CHANNEL_SELECT
                    OP             <= OP_PERIOD;
                    state          <= S_REQ;
                end
            end

            S_SWEEP_GO: begin
                CHANNEL_SELECT <= sweep_pin;
                OP             <= OP_PERIOD;
                state          <= S_REQ;
            end

            S_REQ: begin                               // Step 2: assert REQ_MEAS
                REQ_MEAS <= 1'b1;
                state    <= S_WAIT_ACK;
            end

            S_WAIT_ACK: if (ack_s) begin              // Step 3: ACK received
                lat_data <= DATA_OUT;
                lat_th   <= T_HIGH;
                lat_hi   <= CONN_HI;
                lat_lo   <= CONN_LO;
                err_led  <= TIMEOUT_FLAG;
                REQ_MEAS <= 1'b0;                      // "disables REQ_MEAS"
                state    <= S_WAIT_REL;
            end

            S_WAIT_REL: if (!ack_s) state <= S_BUILD;  // 4-phase completion

            S_BUILD: begin
                resp_idx <= 4'd0;
                if (cmd == CMD_CONNTEST) begin
                    resp[0] <= lat_hi[31:24]; resp[1] <= lat_hi[23:16];
                    resp[2] <= lat_hi[15:8];  resp[3] <= lat_hi[7:0];
                    resp[4] <= lat_lo[31:24]; resp[5] <= lat_lo[23:16];
                    resp[6] <= lat_lo[15:8];  resp[7] <= lat_lo[7:0];
                    resp_len <= 4'd8;
                end else if (cmd == CMD_MEAS_HL || cmd == CMD_SWEEP_HL) begin
                    resp[0] <= lat_th[23:16];   resp[1] <= lat_th[15:8];   resp[2] <= lat_th[7:0];
                    resp[3] <= lat_data[23:16]; resp[4] <= lat_data[15:8]; resp[5] <= lat_data[7:0];
                    resp_len <= 4'd6;
                end else begin                         // CMD_MEASURE and CMD_SWEEP
                    resp[0] <= lat_data[23:16]; resp[1] <= lat_data[15:8]; resp[2] <= lat_data[7:0];
                    resp_len <= 4'd3;
                end
                state <= S_SEND;
            end

            S_SEND: begin
                if (resp_idx < resp_len) begin
                    UART_TX_DATA <= resp[resp_idx];
                    UART_TX_DV   <= 1'b1;
                    state        <= S_SEND_WAIT;
                end else if (in_sweep)
                    state <= S_SWEEP_NXT;
                else
                    state <= S_IDLE;
            end

            S_SEND_WAIT: if (UART_TX_DONE) begin
                resp_idx <= resp_idx + 4'd1;
                state    <= S_SEND;
            end

            S_SWEEP_NXT: begin
                if (sweep_pin == N_PINS-1) begin
                    in_sweep <= 1'b0;
                    state    <= S_IDLE;
                end else begin
                    sweep_pin <= sweep_pin + 5'd1;
                    state     <= S_SWEEP_GO;
                end
            end

            default: state <= S_IDLE;
            endcase
        end
    end
endmodule
