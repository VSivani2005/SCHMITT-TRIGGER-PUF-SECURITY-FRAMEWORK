/*
 * main.c -- Schmitt-trigger GPIO PUF on the Raspberry Pi Pico (RP2040).
 *
 * Microcontroller port of Grossi et al., IEEE Access 13 (2025): the paper
 * claims the PUF works on microcontrollers but measures only FPGAs.
 *
 *  24 PUF inputs: GP0..GP21, GP26, GP27  -- all shorted to node Vx
 *  PIN_OUT      : GP22  --[R 22k]-- Vx --[C 1n]-- GND
 *  Host link    : USB CDC (same binary protocol as the FPGA, docs/PROTOCOL.md)
 *
 * RP2040 specifics that matter for this PUF:
 *  - every GPIO input has a SCHMITT enable bit (PADS_BANK0, default on);
 *    command 0x10 switches it off for the ablation experiment;
 *  - pads come out of reset with PULL-DOWNS enabled: 24 x ~50k in parallel
 *    (~2k to GND) would kill the oscillator, so all pulls are disabled;
 *  - the supply can be swept: pull 3V3_EN low (disables the on-board SMPS)
 *    and feed 3V3 from a bench supply (see docs/HARDWARE.md).
 */
#include <stdio.h>
#include <string.h>
#include "pico/stdlib.h"
#include "pico/stdio_usb.h"
#include "hardware/pio.h"
#include "hardware/gpio.h"
#include "hardware/adc.h"
#include "hardware/clocks.h"
#include "relax.pio.h"
#include "pufkey.h"

#define N_PINS      24
#define PIN_OUT     22
#define FW_VERSION  0x83          /* bit 7 = MCU platform, low bits = protocol v3 */
#define TIMEOUT_US  200000u       /* per oscillation period (dead channel) */
#define DISCARD     2             /* pairs dropped after (re)starting the SM */
#define ERR24       0xFFFFFFu

static const uint8_t PIN_GPIO[N_PINS] = {
    0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 26, 27};

static PIO pio = pio0;
static const uint sm = 0;
static uint prog_off;
static pio_sm_config cfg;
static uint32_t tick_ps;
static uint8_t helper[256];
static size_t helper_len = 0;
static uint32_t last_compute_us = 0;

/* ------------------------------------------------------------------ I/O */
static int rx_byte(uint32_t timeout_us) {
    int c = getchar_timeout_us(timeout_us);
    return c == PICO_ERROR_TIMEOUT ? -1 : c;
}
static void tx8(uint8_t b) { putchar_raw(b); }
static void tx24(uint32_t v) { tx8(v >> 16); tx8(v >> 8); tx8(v); }
static void tx32(uint32_t v) { tx8(v >> 24); tx8(v >> 16); tx8(v >> 8); tx8(v); }

/* ------------------------------------------------------------------ setup */
static void puf_pins_init(bool schmitt) {
    for (int i = 0; i < N_PINS; i++) {
        uint g = PIN_GPIO[i];
        gpio_init(g);                         /* SIO, input */
        gpio_set_dir(g, GPIO_IN);
        gpio_disable_pulls(g);                /* essential, see header */
        gpio_set_input_enabled(g, true);
        gpio_set_input_hysteresis_enabled(g, schmitt);
    }
}

static void pio_init_relax(void) {
    prog_off = pio_add_program(pio, &relax_program);
    cfg = relax_program_get_default_config(prog_off);
    sm_config_set_sideset_pins(&cfg, PIN_OUT);
    sm_config_set_in_shift(&cfg, false, true, 32);      /* autopush every 32 bits */
    sm_config_set_fifo_join(&cfg, PIO_FIFO_JOIN_RX);    /* 8-deep RX FIFO */
    sm_config_set_clkdiv(&cfg, 1.0f);
    pio_gpio_init(pio, PIN_OUT);
    gpio_set_drive_strength(PIN_OUT, GPIO_DRIVE_STRENGTH_12MA);
    gpio_set_slew_rate(PIN_OUT, GPIO_SLEW_RATE_SLOW);
    pio_sm_set_consecutive_pindirs(pio, sm, PIN_OUT, 1, true);
}

static void start_channel(int ch) {
    pio_sm_set_enabled(pio, sm, false);
    sm_config_set_jmp_pin(&cfg, PIN_GPIO[ch]);
    pio_sm_init(pio, sm, prog_off + relax_offset_start, &cfg);   /* clears FIFOs */
    pio_sm_set_enabled(pio, sm, true);
}

/* --------------------------------------------------------------- measuring */
static bool get_pair(uint32_t *th, uint32_t *tl) {
    uint32_t deadline = time_us_32() + TIMEOUT_US;
    while (pio_sm_get_rx_fifo_level(pio, sm) < 2)
        if ((int32_t)(time_us_32() - deadline) > 0) return false;
    uint32_t x = pio_sm_get(pio, sm), y = pio_sm_get(pio, sm);
    *th = 2u * (0xFFFFFFFFu - x) + 4u;
    *tl = 2u * (0xFFFFFFFFu - y) + 3u;
    return true;
}

/* Starts the oscillator on `ch`, discards the transient, then accumulates
 * `count` consecutive periods. Returns false on timeout (dead channel). */
static bool measure_acc(int ch, int count, uint32_t *sum_h, uint32_t *sum_l) {
    uint32_t th, tl;
    start_channel(ch);
    for (int i = 0; i < DISCARD; i++)
        if (!get_pair(&th, &tl)) return false;
    *sum_h = *sum_l = 0;
    for (int i = 0; i < count; i++) {
        if (!get_pair(&th, &tl)) return false;
        *sum_h += th;
        *sum_l += tl;
    }
    return true;
}

static bool measure_one(int ch, uint32_t *th, uint32_t *per) {
    uint32_t h, l;
    if (ch < 0 || ch >= N_PINS || !measure_acc(ch, 1, &h, &l)) return false;
    *th = h > ERR24 - 1 ? ERR24 - 1 : h;
    *per = (h + l) > ERR24 - 1 ? ERR24 - 1 : h + l;
    return true;
}

static void conntest(uint32_t *hi, uint32_t *lo) {
    pio_sm_set_enabled(pio, sm, false);
    gpio_set_function(PIN_OUT, GPIO_FUNC_SIO);
    gpio_set_dir(PIN_OUT, GPIO_OUT);
    gpio_put(PIN_OUT, 1);
    sleep_ms(2);                                     /* 2 ms = 90 RC */
    uint32_t a = gpio_get_all();
    gpio_put(PIN_OUT, 0);
    sleep_ms(2);
    uint32_t b = gpio_get_all();
    *hi = *lo = 0;
    for (int i = 0; i < N_PINS; i++) {
        *hi |= ((a >> PIN_GPIO[i]) & 1u) << i;
        *lo |= ((b >> PIN_GPIO[i]) & 1u) << i;
    }
    pio_gpio_init(pio, PIN_OUT);                     /* back to the PIO */
}

static uint16_t temp_raw(void) {
    adc_select_input(4);
    return adc_read();
}

/* ------------------------------------------------------------ key generation */
static void cmd_keygen(int avg) {
    static uint32_t sh[N_PINS], sl[N_PINS];
    uint8_t key[32], fp[8];
    int nerr = -1, st;
    uint32_t t0 = time_us_32();
    bool ok = true;
    for (int p = 0; p < N_PINS && ok; p++)
        ok = measure_acc(p, avg, &sh[p], &sl[p]);
    uint32_t t1 = time_us_32();
    if (!ok)
        st = PUFKEY_BAD_HELPER + 1;                  /* 4 = measurement timeout */
    else
        st = pufkey_reconstruct(helper, helper_len, sh, sl, N_PINS, key, fp, &nerr);
    last_compute_us = time_us_32() - t1;
    tx8((uint8_t)st);
    for (int i = 0; i < 8; i++) tx8(st == PUFKEY_OK ? fp[i] : 0);
    tx8((uint8_t)(nerr < 0 ? 0xFF : nerr));
    tx32(time_us_32() - t0);
    memset(key, 0, sizeof key);
}

/* ---------------------------------------------------------------------- main */
int main(void) {
    stdio_init_all();
    stdio_set_translate_crlf(&stdio_usb, false);
    puf_pins_init(true);
    pio_init_relax();
    adc_init();
    adc_set_temp_sensor_enabled(true);
    tick_ps = (uint32_t)(1000000000000ull / clock_get_hz(clk_sys));
    start_channel(0);                                /* oscillate on channel 0 */

    for (;;) {
        int c = rx_byte(1000000);
        if (c < 0) continue;
        int a, b;
        uint32_t th, per, hi, lo;
        switch (c) {
        case 0x01: tx8(0xA5); tx8(N_PINS); tx8(FW_VERSION); break;
        case 0x02: tx32(tick_ps); break;
        case 0x0A:
            if ((a = rx_byte(10000)) < 0) break;
            tx24(measure_one(a, &th, &per) ? per : ERR24);
            break;
        case 0x0C:
            if ((a = rx_byte(10000)) < 0) break;
            if (measure_one(a, &th, &per)) { tx24(th); tx24(per); }
            else { tx24(ERR24); tx24(ERR24); }
            break;
        case 0x0B:
            for (int p = 0; p < N_PINS; p++) tx24(measure_one(p, &th, &per) ? per : ERR24);
            break;
        case 0x0E:
            for (int p = 0; p < N_PINS; p++) {
                if (measure_one(p, &th, &per)) { tx24(th); tx24(per); }
                else { tx24(ERR24); tx24(ERR24); }
            }
            break;
        case 0x0D: conntest(&hi, &lo); tx32(hi); tx32(lo); break;
        case 0x10:
            if ((a = rx_byte(10000)) < 0) break;
            for (int i = 0; i < N_PINS; i++) gpio_set_input_hysteresis_enabled(PIN_GPIO[i], a != 0);
            tx8(0x10);
            break;
        case 0x11: { uint16_t t = temp_raw(); tx8(t >> 8); tx8(t & 0xFF); } break;
        case 0x20: {
            if ((a = rx_byte(10000)) < 0) break;
            size_t n = 0;
            while (n < (size_t)a) {
                int v = rx_byte(10000);
                if (v < 0) break;
                helper[n++] = (uint8_t)v;
            }
            if (n == (size_t)a) { helper_len = n; tx8(0x20); } else tx8(0xEE);
        } break;
        case 0x21:
            if ((a = rx_byte(10000)) < 0 || (b = rx_byte(10000)) < 0) break;
            cmd_keygen((a | (b << 8)) ? (a | (b << 8)) : 1);
            break;
        case 0x22: tx32(last_compute_us); break;
        default: break;                              /* unknown: ignore */
        }
        stdio_flush();
    }
}
