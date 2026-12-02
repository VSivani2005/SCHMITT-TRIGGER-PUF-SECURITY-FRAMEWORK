/*
 * pufkey.h -- on-device key reconstruction for the dual-ordering
 * Schmitt-trigger GPIO PUF key generator. Portable C99, no allocation.
 * Bit-exact twin of host/pufkit/keygen.py (reconstruct) and bch.py (decode);
 * cross-checked by host/tests/test_c_vs_python.py.
 */
#ifndef PUFKEY_H
#define PUFKEY_H
#include <stdint.h>
#include <stddef.h>

#define PUFKEY_MAX_PINS 32

enum {
    PUFKEY_OK          = 0,
    PUFKEY_ECC_FAIL    = 1,   /* more errors than the BCH code corrects     */
    PUFKEY_TAG_FAIL    = 2,   /* miscorrection, or helper data was altered  */
    PUFKEY_BAD_HELPER  = 3,
    PUFKEY_FAIL        = 1    /* hardened build (PUFKEY_UNIFORM_FAIL): every
                                 secret-dependent failure returns this code,
                                 after the same work as a success. Format
                                 errors (3) depend only on public helper data. */
};

/* sum_h[i], sum_l[i]: sums (or means) of t_H and t_L of pin i over the
 * averaging window, in any time unit (only the ordering is used).        */
int pufkey_reconstruct(const uint8_t *helper, size_t helper_len,
                       const uint32_t *sum_h, const uint32_t *sum_l, int n_pins,
                       uint8_t key[32], uint8_t fingerprint[8], int *n_errors);

/* building blocks, exposed for tests */
typedef struct { uint32_t h[8]; uint64_t len; uint8_t buf[64]; size_t fill; } sha256_ctx;
void sha256_init(sha256_ctx *c);
void sha256_update(sha256_ctx *c, const uint8_t *d, size_t n);
void sha256_final(sha256_ctx *c, uint8_t out[32]);

/* r: n = 2^m-1 entries of 0/1, corrected in place. Errors at positions >= L
 * (the shortened part) count as failure. Returns #errors or -1. */
int bch_decode(int m, int t, uint8_t *r, int L);

#endif
