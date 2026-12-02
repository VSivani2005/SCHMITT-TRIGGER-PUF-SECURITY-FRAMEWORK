`timescale 1ns / 1ps
//==============================================================================
// period_measurement.v -- 'PERIOD MEASUREMENT' block of Fig. 3, CLK_100MHz.
//
// Faithful to Sec. III and Fig. 5 of the paper:
//  * PIN_OUT = ~PIN_SELECTED, continuously and combinationally. The astable
//    oscillator therefore runs all the time on the selected channel (Fig. 5
//    shows PIN_OUT toggling before REQ_MEAS rises). This matters: the first
//    edge after a request is a genuine threshold crossing, so the measured
//    interval is exactly P_i = t_H,i + t_L,i of Eq. (5).
//  * After REQ_MEAS the FSM steps through status = 0..4 exactly as in Fig. 5:
//        0 IDLE        wait for REQ_MEAS
//        1 WAIT_LOW    wait until PIN_OUT is low
//        2 WAIT_RISE   wait for a PIN_OUT rising edge  (Vx crossed V_iL)
//        3 COUNT_HIGH  count CLK_100MHz cycles while PIN_OUT high (t_H,i)
//        4 COUNT_LOW   keep counting while PIN_OUT low (t_L,i); at the next
//                      rising edge DATA_OUT[23:0] = full period, ACK_MEAS
//  * DATA_OUT is the number of CLK_100MHz cycles in one period (10 ns LSB).
//
// Additions (not described in the paper, documented in docs/ANALYSIS.md):
//  * T_HIGH[23:0]: count captured at the falling edge (t_H,i alone). Free
//    by-product of the same counter; lets the host estimate V_iH and V_iL.
//  * Timeout -> DATA_OUT = 24'hFFFFFF, so a dead channel cannot hang the FSM.
//  * 4-phase REQ/ACK handshake: ACK_MEAS is held high until REQ_MEAS drops.
//    A one-cycle 100 MHz ACK pulse could be missed by the 10 MHz domain.
//  * OP_CONNTEST (status 5,6): forces PIN_OUT high, waits SETTLE_CYC, samples
//    every PIN_in; forces it low, waits, samples again. A pin wired to Vx
//    reads 1 then 0. This is a wiring test, not part of the PUF.
//==============================================================================
module period_measurement #(
    parameter integer N_PINS     = 30,
    parameter [23:0]  TIMEOUT    = 24'hFFFFFE,   // ~167 ms per phase
    parameter integer SETTLE_CYC = 100_000       // 1 ms = 45 RC (R=22k, C=1n)
)(
    input  wire              clk,                // CLK_100MHz
    input  wire              rst,
    // from UART CONTROLLER (CLK_10MHz domain)
    input  wire              REQ_MEAS,           // async level
    input  wire [1:0]        OP,                 // quasi-static, valid with REQ
    // analog-side signals
    input  wire              PIN_SELECTED,       // async (MUX output)
    input  wire [N_PINS-1:0] ST_OUT,             // async, all pins (conntest)
    output wire              PIN_OUT,            // to the output driver
    // results (stable while ACK_MEAS = 1)
    output reg               ACK_MEAS,
    output reg  [23:0]       DATA_OUT,
    output reg  [23:0]       T_HIGH,
    output reg  [31:0]       CONN_HI,
    output reg  [31:0]       CONN_LO,
    output reg               TIMEOUT_FLAG,
    output reg  [4:0]        status
);
    localparam [1:0] OP_PERIOD = 2'd0, OP_CONNTEST = 2'd1;

    localparam [4:0] ST_IDLE = 5'd0, ST_WAIT_LOW = 5'd1, ST_WAIT_RISE = 5'd2,
                     ST_COUNT_HIGH = 5'd3, ST_COUNT_LOW = 5'd4,
                     ST_CONN_HI = 5'd5, ST_CONN_LO = 5'd6;

    // ------------------------------------------------------------- output path
    reg force_en  = 1'b0;
    reg force_val = 1'b0;
    assign PIN_OUT = force_en ? force_val : ~PIN_SELECTED;

    // ---------------------------------------------------------- synchronisers
    (* ASYNC_REG = "TRUE" *) reg req_m = 1'b0, req_s = 1'b0;
    (* ASYNC_REG = "TRUE" *) reg po_m  = 1'b0, po_s  = 1'b0;
    (* ASYNC_REG = "TRUE" *) reg [N_PINS-1:0] pin_m, pin_s;
    reg po_d = 1'b0;

    always @(posedge clk) begin
        req_m <= REQ_MEAS;  req_s <= req_m;
        po_m  <= PIN_OUT;   po_s  <= po_m;   po_d <= po_s;
        pin_m <= ST_OUT;    pin_s <= pin_m;
    end

    wire rise = po_s & ~po_d;
    wire fall = ~po_s & po_d;

    // -------------------------------------------------------------------- FSM
    reg [23:0] cnt;

    always @(posedge clk) begin
        if (rst) begin
            status       <= ST_IDLE;
            ACK_MEAS     <= 1'b0;
            DATA_OUT     <= 24'd0;
            T_HIGH       <= 24'd0;
            CONN_HI      <= 32'd0;
            CONN_LO      <= 32'd0;
            TIMEOUT_FLAG <= 1'b0;
            force_en     <= 1'b0;
            force_val    <= 1'b0;
            cnt          <= 24'd0;
        end else begin
            case (status)
            ST_IDLE: begin
                cnt <= 24'd0;
                if (!req_s)
                    ACK_MEAS <= 1'b0;                  // 4-phase: release ACK
                else if (!ACK_MEAS) begin              // new request
                    TIMEOUT_FLAG <= 1'b0;
                    if (OP == OP_CONNTEST) begin
                        force_en  <= 1'b1;
                        force_val <= 1'b1;
                        status    <= ST_CONN_HI;
                    end else
                        status    <= ST_WAIT_LOW;
                end
            end

            ST_WAIT_LOW: begin
                if (!po_s)                 begin cnt <= 24'd0; status <= ST_WAIT_RISE; end
                else if (cnt == TIMEOUT)   fail();
                else                       cnt <= cnt + 24'd1;
            end

            ST_WAIT_RISE: begin
                if (rise)                  begin cnt <= 24'd1; status <= ST_COUNT_HIGH; end
                else if (cnt == TIMEOUT)   fail();
                else                       cnt <= cnt + 24'd1;
            end

            ST_COUNT_HIGH: begin
                if (fall)                  begin T_HIGH <= cnt; cnt <= cnt + 24'd1; status <= ST_COUNT_LOW; end
                else if (cnt == TIMEOUT)   fail();
                else                       cnt <= cnt + 24'd1;
            end

            ST_COUNT_LOW: begin
                if (rise) begin                       // cycles between two rises
                    DATA_OUT <= cnt;
                    ACK_MEAS <= 1'b1;
                    status   <= ST_IDLE;
                end
                else if (cnt == TIMEOUT)   fail();
                else                       cnt <= cnt + 24'd1;
            end

            ST_CONN_HI: begin
                if (cnt == SETTLE_CYC) begin
                    CONN_HI   <= {{(32-N_PINS){1'b0}}, pin_s};
                    force_val <= 1'b0;
                    cnt       <= 24'd0;
                    status    <= ST_CONN_LO;
                end else cnt <= cnt + 24'd1;
            end

            ST_CONN_LO: begin
                if (cnt == SETTLE_CYC) begin
                    CONN_LO  <= {{(32-N_PINS){1'b0}}, pin_s};
                    force_en <= 1'b0;                  // oscillator resumes
                    ACK_MEAS <= 1'b1;
                    status   <= ST_IDLE;
                end else cnt <= cnt + 24'd1;
            end

            default: status <= ST_IDLE;
            endcase
        end
    end

    task fail;
        begin
            DATA_OUT     <= 24'hFFFFFF;
            T_HIGH       <= 24'hFFFFFF;
            TIMEOUT_FLAG <= 1'b1;
            ACK_MEAS     <= 1'b1;
            status       <= ST_IDLE;
        end
    endtask

endmodule
