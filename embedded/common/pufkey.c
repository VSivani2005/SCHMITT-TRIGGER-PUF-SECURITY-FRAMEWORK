/*
 * pufkey.c -- see pufkey.h. Mirrors host/pufkit/keygen.py + bch.py.
 */
#include "pufkey.h"
#include <string.h>

/* =================================================================== SHA-256 */
static const uint32_t K256[64] = {
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
    0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
    0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
    0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
    0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2};

#define ROR(x, n) (((x) >> (n)) | ((x) << (32 - (n))))

static void sha256_block(sha256_ctx *c, const uint8_t *p) {
    uint32_t w[64], a, b, cc, d, e, f, g, h, t1, t2;
    int i;
    for (i = 0; i < 16; i++)
        w[i] = ((uint32_t)p[4*i] << 24) | ((uint32_t)p[4*i+1] << 16) |
               ((uint32_t)p[4*i+2] << 8) | p[4*i+3];
    for (i = 16; i < 64; i++) {
        uint32_t s0 = ROR(w[i-15], 7) ^ ROR(w[i-15], 18) ^ (w[i-15] >> 3);
        uint32_t s1 = ROR(w[i-2], 17) ^ ROR(w[i-2], 19) ^ (w[i-2] >> 10);
        w[i] = w[i-16] + s0 + w[i-7] + s1;
    }
    a = c->h[0]; b = c->h[1]; cc = c->h[2]; d = c->h[3];
    e = c->h[4]; f = c->h[5]; g = c->h[6]; h = c->h[7];
    for (i = 0; i < 64; i++) {
        t1 = h + (ROR(e, 6) ^ ROR(e, 11) ^ ROR(e, 25)) + ((e & f) ^ (~e & g)) + K256[i] + w[i];
        t2 = (ROR(a, 2) ^ ROR(a, 13) ^ ROR(a, 22)) + ((a & b) ^ (a & cc) ^ (b & cc));
        h = g; g = f; f = e; e = d + t1; d = cc; cc = b; b = a; a = t1 + t2;
    }
    c->h[0] += a; c->h[1] += b; c->h[2] += cc; c->h[3] += d;
    c->h[4] += e; c->h[5] += f; c->h[6] += g; c->h[7] += h;
}

void sha256_init(sha256_ctx *c) {
    static const uint32_t iv[8] = {0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,
                                   0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
    memcpy(c->h, iv, sizeof iv);
    c->len = 0;
    c->fill = 0;
}

void sha256_update(sha256_ctx *c, const uint8_t *d, size_t n) {
    while (n--) {
        c->buf[c->fill++] = *d++;
        c->len += 8;
        if (c->fill == 64) { sha256_block(c, c->buf); c->fill = 0; }
    }
}

void sha256_final(sha256_ctx *c, uint8_t out[32]) {
    uint64_t len = c->len;
    uint8_t pad = 0x80;
    sha256_update(c, &pad, 1);
    pad = 0;
    while (c->fill != 56) sha256_update(c, &pad, 1);
    for (int i = 7; i >= 0; i--) { uint8_t b = (uint8_t)(len >> (8 * i)); sha256_update(c, &b, 1); }
    for (int i = 0; i < 8; i++) {
        out[4*i] = (uint8_t)(c->h[i] >> 24); out[4*i+1] = (uint8_t)(c->h[i] >> 16);
        out[4*i+2] = (uint8_t)(c->h[i] >> 8); out[4*i+3] = (uint8_t)c->h[i];
    }
}

/* ======================================================================= BCH */
#define BCH_MAX_N 255
#define BCH_MAX_T 16
static uint8_t gf_exp[2 * BCH_MAX_N], gf_log[BCH_MAX_N + 1];
static int gf_n = 0, gf_m = 0;

static void gf_init(int m) {
    static const int prim[9] = {0,0,0,0,0, 0x25, 0x43, 0x89, 0x11D};
    if (gf_m == m) return;
    gf_m = m;
    gf_n = (1 << m) - 1;
    int x = 1;
    for (int i = 0; i < gf_n; i++) {
        gf_exp[i] = (uint8_t)x;
        gf_log[x] = (uint8_t)i;
        x <<= 1;
        if (x & (1 << m)) x ^= prim[m];
    }
    for (int i = gf_n; i < 2 * gf_n; i++) gf_exp[i] = gf_exp[i - gf_n];
}

static int gf_mul(int a, int b) { return (a && b) ? gf_exp[gf_log[a] + gf_log[b]] : 0; }
static int gf_inv(int a) { return gf_exp[(gf_n - gf_log[a]) % gf_n]; }
static int gf_pow_a(long e) { long r = e % gf_n; if (r < 0) r += gf_n; return gf_exp[r]; }

int bch_decode(int m, int t, uint8_t *r, int L) {
    if (m < 5 || m > 8 || t < 1 || t > BCH_MAX_T) return -1;
    gf_init(m);
    int n = gf_n, S[2 * BCH_MAX_T], any = 0;
    for (int j = 1; j <= 2 * t; j++) {
        int s = 0;
        for (int i = 0; i < n; i++)
            if (r[i]) s ^= gf_pow_a((long)i * j);
        S[j - 1] = s;
        any |= s;
    }
#ifndef PUFKEY_UNIFORM_FAIL
    if (!any) return 0;
#else
    (void)any;
#endif

    /* Berlekamp-Massey (same steps as bch.py) */
    int C[2 * BCH_MAX_T + 1] = {0}, B[2 * BCH_MAX_T + 1] = {0}, T[2 * BCH_MAX_T + 1];
    int len = 2 * t + 1, Lr = 0, mshift = 1, b = 1;
    C[0] = B[0] = 1;
    for (int k = 0; k < 2 * t; k++) {
        int d = S[k];
        for (int i = 1; i <= Lr; i++) d ^= gf_mul(C[i], S[k - i]);
        if (d == 0) {
            mshift++;
        } else if (2 * Lr <= k) {
            memcpy(T, C, sizeof(int) * len);
            int coef = gf_mul(d, gf_inv(b));
            for (int i = 0; i < len - mshift; i++) C[i + mshift] ^= gf_mul(coef, B[i]);
            Lr = k + 1 - Lr;
            memcpy(B, T, sizeof(int) * len);
            b = d;
            mshift = 1;
        } else {
            int coef = gf_mul(d, gf_inv(b));
            for (int i = 0; i < len - mshift; i++) C[i + mshift] ^= gf_mul(coef, B[i]);
            mshift++;
        }
    }
#ifdef PUFKEY_UNIFORM_FAIL
    /* Hardened variant: no early exit, so a decoding failure costs the same
     * Chien search as a success. Data-dependent branches inside the GF
     * arithmetic remain (measured in experiment N5). */
    int fail = 0;
    if (Lr > t) { fail = 1; Lr = t; }
    int pos[BCH_MAX_T], np = 0;
    for (int i = 0; i < n; i++) {
        int v = 0;
        for (int j = 0; j <= Lr; j++)
            if (C[j]) v ^= gf_mul(C[j], gf_pow_a(-(long)i * j));
        if (v == 0) {
            if (np < BCH_MAX_T) pos[np] = i;
            np++;
        }
    }
    if (np != Lr || np > BCH_MAX_T) fail = 1;
    for (int i = 0; i < np && i < BCH_MAX_T; i++) if (pos[i] >= L) fail = 1;
    if (fail) return -1;
    for (int i = 0; i < np; i++) r[pos[i]] ^= 1;
    return np;
#else
    if (Lr > t) return -1;

    /* Chien search */
    int pos[BCH_MAX_T], np = 0;
    for (int i = 0; i < n; i++) {
        int v = 0;
        for (int j = 0; j <= Lr; j++)
            if (C[j]) v ^= gf_mul(C[j], gf_pow_a(-(long)i * j));
        if (v == 0) {
            if (np == BCH_MAX_T) return -1;
            pos[np++] = i;
        }
    }
    if (np != Lr) return -1;
    for (int i = 0; i < np; i++) if (pos[i] >= L) return -1;
    for (int i = 0; i < np; i++) r[pos[i]] ^= 1;
    return np;
#endif
}

/* ============================================================ Lehmer-Gray */
static int digit_width(int r) {
    int w = 0;
    if (r <= 1) return 0;
    while ((1 << w) < r) w++;
    return w;
}

static int build_w(const int64_t *va, const int64_t *vb, const uint8_t *ga, const uint8_t *gb,
                   int n, int G, uint8_t *w, int maxbits) {
    int pos = 0;
    for (int f = 0; f < 2; f++) {
        const int64_t *v = f ? vb : va;
        const uint8_t *gr = f ? gb : ga;
        for (int gi = 0; gi < G; gi++) {
            int mem[PUFKEY_MAX_PINS], g = 0;
            for (int p = 0; p < n; p++) if (gr[p] == gi) mem[g++] = p;
            for (int k = 0; k < g; k++) {
                int d = 0, wd = digit_width(g - k);
                for (int l = k + 1; l < g; l++) if (v[mem[l]] < v[mem[k]]) d++;
                int gc = d ^ (d >> 1);
                for (int bb = 0; bb < wd; bb++) {
                    if (pos >= maxbits) return -1;
                    w[pos++] = (uint8_t)((gc >> (wd - 1 - bb)) & 1);
                }
            }
        }
    }
    return pos;
}

/* ============================================================ reconstruct */
static void hash3(const char *label, const uint8_t *a, size_t na, const uint8_t *b, size_t nb,
                  uint8_t out[32]) {
    sha256_ctx c;
    sha256_init(&c);
    sha256_update(&c, (const uint8_t *)label, strlen(label));
    sha256_update(&c, a, na);
    if (b) sha256_update(&c, b, nb);
    sha256_final(&c, out);
}

#ifdef PUFKEY_HEADER_POLICY
/* Header bytes [0..9] fixed at enrolment and kept in device NVM: any helper
 * whose header differs is rejected before it is parsed. */
uint8_t pufkey_nvm_header[10];
#endif
#ifdef PUFKEY_ANCHOR
/* First 16 bytes of SHA-256("PUFANCHOR" || helper), kept in device OTP/NVM:
 * only the enrolled helper (or one written by an authorised refresh) is used. */
uint8_t pufkey_nvm_anchor[16];
#endif

int pufkey_reconstruct(const uint8_t *hp, size_t hl, const uint32_t *sum_h, const uint32_t *sum_l,
                       int n_pins, uint8_t key[32], uint8_t fp[8], int *n_errors) {
    *n_errors = -1;
#ifdef PUFKEY_ANCHOR
    {
        uint8_t d[32], diff = 0;
        hash3("PUFANCHOR", hp, hl, 0, 0, d);
        for (int i = 0; i < 16; i++) diff |= (uint8_t)(d[i] ^ pufkey_nvm_anchor[i]);
        if (diff) return PUFKEY_BAD_HELPER;
    }
#endif
#ifdef PUFKEY_HEADER_POLICY
    if (hl < 10) return PUFKEY_BAD_HELPER;
    {
        uint8_t diff = 0;
        for (int i = 0; i < 10; i++) diff |= (uint8_t)(hp[i] ^ pufkey_nvm_header[i]);
        if (diff) return PUFKEY_BAD_HELPER;
    }
#endif
    if (hl < 10 || hp[0] != 1) return PUFKEY_BAD_HELPER;
    int N = hp[1], G = hp[2], m = hp[3], t = hp[4], mode = hp[5];
    int beta_q = (int16_t)((hp[6] << 8) | hp[7]);
    int L = (hp[8] << 8) | hp[9];
    int nb = (L + 7) / 8;
    size_t core_len = 10 + 2 * (size_t)N + nb;
    if (N != n_pins || N > PUFKEY_MAX_PINS || G < 1 || m < 5 || m > 8 ||
        L > (1 << m) - 1 || hl != core_len + 16 || mode > 1)
        return PUFKEY_BAD_HELPER;
    const uint8_t *ga = hp + 10, *gb = hp + 10 + N, *s = hp + 10 + 2 * N, *tag = hp + core_len;

    int64_t va[PUFKEY_MAX_PINS], vb[PUFKEY_MAX_PINS];
    for (int i = 0; i < N; i++) {
        int64_t h = sum_h[i], l = sum_l[i];
        if (mode == 0) { va[i] = h; vb[i] = l; }
        else { int64_t P = h + l, D = h - l; va[i] = P; vb[i] = D * 4096 - (int64_t)beta_q * P; }
    }
    uint8_t w[BCH_MAX_N], r[BCH_MAX_N];
    if (build_w(va, vb, ga, gb, N, G, w, BCH_MAX_N) != L) return PUFKEY_BAD_HELPER;

    int n = (1 << m) - 1;
    for (int i = 0; i < n; i++)
        r[i] = (i < L) ? (uint8_t)(((s[i >> 3] >> (i & 7)) & 1) ^ w[i]) : 0;
    int ne = bch_decode(m, t, r, L);
#ifdef PUFKEY_UNIFORM_FAIL
    /* Same work on every path; one failure code; key cleared on failure. */
    int ecc_fail = ne < 0;
    *n_errors = ecc_fail ? -1 : ne;
    uint8_t wb[32] = {0}, h[32], k2[32];
    for (int i = 0; i < L; i++)
        if (((s[i >> 3] >> (i & 7)) & 1) ^ r[i]) wb[i >> 3] |= (uint8_t)(1 << (i & 7));
    hash3("PUFTAG", wb, nb, hp, core_len, h);
    uint8_t diff = 0;
    for (int i = 0; i < 16; i++) diff |= h[i] ^ tag[i];
    hash3("PUFKEY", wb, nb, hp, core_len, k2);
    hash3("PUFFP", k2, 32, NULL, 0, h);
    uint8_t okmask = (uint8_t)(0 - (uint8_t)((diff == 0) & !ecc_fail));
    for (int i = 0; i < 32; i++) key[i] = k2[i] & okmask;
    for (int i = 0; i < 8; i++) fp[i] = h[i] & okmask;
    return okmask ? PUFKEY_OK : PUFKEY_FAIL;
#else
    if (ne < 0) return PUFKEY_ECC_FAIL;
    *n_errors = ne;

    uint8_t wb[32] = {0}, h[32];
    for (int i = 0; i < L; i++)
        if (((s[i >> 3] >> (i & 7)) & 1) ^ r[i]) wb[i >> 3] |= (uint8_t)(1 << (i & 7));
    hash3("PUFTAG", wb, nb, hp, core_len, h);
    uint8_t diff = 0;
    for (int i = 0; i < 16; i++) diff |= h[i] ^ tag[i];
    if (diff) return PUFKEY_TAG_FAIL;
    hash3("PUFKEY", wb, nb, hp, core_len, key);
    hash3("PUFFP", key, 32, NULL, 0, h);
    memcpy(fp, h, 8);
    return PUFKEY_OK;
#endif
}
