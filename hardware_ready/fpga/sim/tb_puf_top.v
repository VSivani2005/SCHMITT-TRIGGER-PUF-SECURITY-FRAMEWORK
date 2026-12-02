`timescale 1ns / 1ps
//==============================================================================
// tb_puf_top.v -- self-checking testbench for puf_top (30 pins)
//
// Analog model of Fig. 1: one node Vx, R from PIN_OUT, C to GND, integrated
// every 5 ns (Eq. 1 and 3). Each of the 30 inputs is a hysteresis comparator
// with its own V_iH / V_iL drawn around 1.70 V / 1.50 V (sigma 10 mV). These
// are not real Artix-7 values; they are chosen so the nominal period is close
// to the paper's 5.48 us (Eq. 5: 22us * ln(1.7*1.8/(1.5*1.6)) = 5.35 us).
//
// Checks:
//   1  PING
//   2  paper command 0x0A on several pins: measured vs Eq. (5), +/- 2 counts
//   3  0x0C tH / period vs Eq. (4) and Eq. (5)
//   4  0x0B SWEEP of all 30 pins vs Eq. (5)
//   5  0x0D CONNTEST with two deliberately unwired pins -> both flagged
//   6  0x0A on an unwired pin -> 0xFFFFFF (timeout), link still alive
//   7  0x0A with pin 31 (invalid) -> 0xFFFFFF without measuring
//   8  lone command byte with no argument -> dropped, next command works
//   4b v3 commands: INFO (tick 10000 ps), TEMP (XADC stub), SWEEP_HL
//
// Run: see sim/run_sim.sh (Icarus Verilog, -DBEHAV_CLK)
//==============================================================================
module tb_puf_top;

    localparam integer N_PINS   = 30;
    localparam real    BIT_NS   = 1.0e9 / 115200.0;
    localparam real    R_OHM    = 22000.0;
    localparam real    C_F      = 1.0e-9;
    localparam real    VDD      = 3.3;
    localparam real    DT_NS    = 5.0;
    localparam integer UNWIRED_A = 7;
    localparam integer UNWIRED_B = 26;

    reg  clk  = 1'b0;
    reg  btnC = 1'b1;
    reg  RsRx = 1'b1;
    wire RsTx;
    wire pin_out;
    wire [15:0] led;
    reg  [N_PINS-1:0] st;          // comparator outputs = what each input buffer reads
    wire [N_PINS-1:0] pin_in;

    // unwired pins are not on Vx: they read a constant 0 (floating input)
    genvar g;
    generate for (g = 0; g < N_PINS; g = g + 1) begin : G
        assign pin_in[g] = (g == UNWIRED_A || g == UNWIRED_B) ? 1'b0 : st[g];
    end endgenerate

    puf_top #(
        .N_PINS(N_PINS),
        .MEAS_TIMEOUT(24'd30000),      // 300 us instead of 167 ms (sim speed)
        .CONN_SETTLE(15000),           // 150 us = 6.8 RC
        .ARG_TIMEOUT(5000)             // 0.5 ms
    ) dut (
        .clk(clk), .btnC(btnC), .RsRx(RsRx), .RsTx(RsTx),
        .pin_in(pin_in), .pin_out(pin_out), .led(led)
    );

    always #5 clk = ~clk;              // 100 MHz board oscillator

    // ---------------------------------------------------------- analog model
    real VIH [0:N_PINS-1];
    real VIL [0:N_PINS-1];
    real Vx;
    integer i, seed;

    function real gauss01;             // Box-Muller from $random
        input integer dummy;
        real u1, u2;
        begin
            u1 = ($unsigned($random(seed)) % 1000000 + 1) / 1000001.0;
            u2 = ($unsigned($random(seed)) % 1000000) / 1000000.0;
            gauss01 = $sqrt(-2.0 * $ln(u1)) * $cos(6.283185307 * u2);
        end
    endfunction

    function real expected_period_ns;  // Eq. (5)
        input integer p;
        expected_period_ns = R_OHM * C_F * 1.0e9 *
            $ln(VIH[p] * (VDD - VIL[p]) / (VIL[p] * (VDD - VIH[p])));
    endfunction

    function real expected_th_ns;      // Eq. (4)
        input integer p;
        expected_th_ns = R_OHM * C_F * 1.0e9 * $ln((VDD - VIL[p]) / (VDD - VIH[p]));
    endfunction

    initial begin
        seed = 12345;
        for (i = 0; i < N_PINS; i = i + 1) begin
            VIH[i] = 1.70 + 0.010 * gauss01(0);
            VIL[i] = 1.50 + 0.010 * gauss01(0);
            st[i]  = 1'b0;
        end
        Vx = 0.0;
    end

    always #(DT_NS) begin
        Vx = Vx + (DT_NS * 1.0e-9) * ((pin_out ? VDD : 0.0) - Vx) / (R_OHM * C_F);
        for (i = 0; i < N_PINS; i = i + 1) begin
            if (!st[i] && Vx >= VIH[i]) st[i] = 1'b1;
            else if (st[i] && Vx <= VIL[i]) st[i] = 1'b0;
        end
    end

    // ---------------------------------------------------------- host side UART
    task send_byte(input [7:0] b);
        integer k;
        begin
            RsRx = 1'b0; #(BIT_NS);
            for (k = 0; k < 8; k = k + 1) begin RsRx = b[k]; #(BIT_NS); end
            RsRx = 1'b1; #(BIT_NS);
        end
    endtask

    // Host receiver runs concurrently (like a real PC UART): the FPGA starts
    // replying during the host's own stop bit, so a receive task started
    // after send_byte() returns would miss the first start bit.
    reg [7:0] rxq [0:1023];
    integer   rx_wr = 0, rx_rd = 0;
    integer   kk;
    reg [7:0] rb;
    always begin
        @(negedge RsTx);
        #(BIT_NS * 1.5);
        for (kk = 0; kk < 8; kk = kk + 1) begin
            rb[kk] = RsTx;
            if (kk < 7) #(BIT_NS);
        end
        rxq[rx_wr] = rb;
        rx_wr = rx_wr + 1;
        #(BIT_NS);                              // now mid stop bit
    end

    task recv_byte(output [7:0] b);
        begin
            wait (rx_rd < rx_wr);
            b = rxq[rx_rd];
            rx_rd = rx_rd + 1;
        end
    endtask

    task recv24(output [23:0] v);
        reg [7:0] b0, b1, b2;
        begin recv_byte(b0); recv_byte(b1); recv_byte(b2); v = {b0, b1, b2}; end
    endtask

    task recv32(output [31:0] v);
        reg [7:0] b0, b1, b2, b3;
        begin recv_byte(b0); recv_byte(b1); recv_byte(b2); recv_byte(b3); v = {b0, b1, b2, b3}; end
    endtask

    // ---------------------------------------------------------- checking
    integer errors = 0;
    integer checks = 0;

    task check_period(input integer p, input [23:0] got, input real exp_ns, input [8*12-1:0] what);
        real exp_c, diff;
        begin
            checks = checks + 1;
            exp_c = exp_ns / 10.0;
            diff  = got - exp_c;
            if (diff < 0) diff = -diff;
            // tolerance: +/-1 count counter quantisation, plus up to 5 ns late
            // detection at each of the 2 threshold crossings in the 5 ns-step
            // analog model (a model artefact, not RTL error) -> 3 counts (0.5%)
            if (diff > 3.0) begin
                errors = errors + 1;
                $display("  FAIL pin %0d %0s: got %0d, Eq. expects %0.1f counts", p, what, got, exp_c);
            end else
                $display("  ok   pin %0d %0s: %0d counts (Eq. %0.1f) = %0.3f us", p, what, got, exp_c, got/100.0);
        end
    endtask

    task expect_eq(input [31:0] got, input [31:0] exp, input [8*24-1:0] what);
        begin
            checks = checks + 1;
            if (got !== exp) begin
                errors = errors + 1;
                $display("  FAIL %0s: got %h expected %h", what, got, exp);
            end else
                $display("  ok   %0s = %h", what, got);
        end
    endtask

    // ---------------------------------------------------------- stimulus
    reg [7:0]  b0, b1, b2;
    reg [23:0] v, th;
    reg [31:0] hi, lo;
    integer p;

    initial begin
        #200 btnC = 1'b0;
        #20000;                                 // MMCM lock + reset release

        $display("\n[1] PING");
        send_byte(8'h01); recv_byte(b0); recv_byte(b1); recv_byte(b2);
        expect_eq(b0, 8'hA5, "ping magic");
        expect_eq(b1, N_PINS, "ping N_PINS");

        $display("\n[2] paper command 0x0A, Eq. (5)");
        for (p = 0; p < 4; p = p + 1) begin
            send_byte(8'd10); send_byte(p); recv24(v);
            check_period(p, v, expected_period_ns(p), "period");
        end
        send_byte(8'd10); send_byte(8'd29); recv24(v);
        check_period(29, v, expected_period_ns(29), "period");

        $display("\n[3] 0x0C t_H and period, Eq. (4)/(5)");
        send_byte(8'h0C); send_byte(8'd5); recv24(th); recv24(v);
        check_period(5, th, expected_th_ns(5), "t_H");
        check_period(5, v,  expected_period_ns(5), "period");

        $display("\n[4] 0x0B SWEEP, all 30 pins");
        send_byte(8'h0B);
        for (p = 0; p < N_PINS; p = p + 1) begin
            recv24(v);
            if (p == UNWIRED_A || p == UNWIRED_B) begin
                expect_eq(v, 24'hFFFFFF, "sweep unwired -> timeout");
            end else
                check_period(p, v, expected_period_ns(p), "sweep");
        end

        $display("\n[4b] v3: 0x02 INFO, 0x11 TEMP, 0x0E SWEEP_HL");
        send_byte(8'h02); recv32(hi);
        expect_eq(hi, 32'd10000, "INFO tick_ps");
        send_byte(8'h11); recv_byte(b0); recv_byte(b1);
        expect_eq({b0, b1}, 16'h09A0, "TEMP raw (stub)");
        send_byte(8'h0E);
        for (p = 0; p < N_PINS; p = p + 1) begin
            recv24(th); recv24(v);
            if (p == UNWIRED_A || p == UNWIRED_B) begin
                expect_eq(v, 24'hFFFFFF, "sweep_hl unwired");
            end else if (p % 7 == 0) begin
                check_period(p, th, expected_th_ns(p), "hl t_H");
                check_period(p, v,  expected_period_ns(p), "hl period");
            end else begin
                check_period(p, v,  expected_period_ns(p), "hl period");
            end
        end

        $display("\n[5] 0x0D CONNTEST");
        send_byte(8'h0D); recv32(hi); recv32(lo);
        expect_eq(hi, 32'h3FFFFFFF & ~(32'd1 << UNWIRED_A) & ~(32'd1 << UNWIRED_B), "conn_hi");
        expect_eq(lo, 32'h00000000, "conn_lo");
        $display("       unwired pins found: %b", ~hi[29:0] | lo[29:0]);

        $display("\n[6] 0x0A on unwired pin %0d", UNWIRED_A);
        send_byte(8'd10); send_byte(UNWIRED_A); recv24(v);
        expect_eq(v, 24'hFFFFFF, "unwired -> 0xFFFFFF");
        send_byte(8'd10); send_byte(8'd1); recv24(v);
        check_period(1, v, expected_period_ns(1), "post-timeout");

        $display("\n[7] invalid pin 31");
        send_byte(8'd10); send_byte(8'd31); recv24(v);
        expect_eq(v, 24'hFFFFFF, "invalid pin");

        $display("\n[8] lone command byte, argument never sent");
        send_byte(8'd10);
        #(700000);                              // > ARG_TIMEOUT (0.5 ms)
        send_byte(8'd10); send_byte(8'd2); recv24(v);
        check_period(2, v, expected_period_ns(2), "after resync");

        $display("\n==== %0d checks, %0d errors ====", checks, errors);
        if (errors == 0) $display("ALL TESTS PASSED");
        else             $display("TESTS FAILED");
        $finish;
    end

    initial begin
        #90_000_000;
        $display("GLOBAL TIMEOUT -- testbench hung");
        $finish;
    end

endmodule
