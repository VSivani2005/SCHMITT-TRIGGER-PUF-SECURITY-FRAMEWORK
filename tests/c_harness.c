/* Reads test cases from stdin, runs pufkey_reconstruct, prints results.
 * Line format:  N hexhelper h0 .. h(N-1) l0 .. l(N-1)
 * Output:       status n_errors fingerprint_hex
 * First line of output: SHA-256("abc") for a known-answer test.          */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../embedded/common/pufkey.h"

static int hexval(char c) { return c <= '9' ? c - '0' : (c | 32) - 'a' + 10; }

int main(void) {
    sha256_ctx c; uint8_t d[32];
    sha256_init(&c); sha256_update(&c, (const uint8_t *)"abc", 3); sha256_final(&c, d);
    for (int i = 0; i < 32; i++) printf("%02x", d[i]);
    printf("\n");

    static char hex[1024];
    int N;
    while (scanf("%d %1023s", &N, hex) == 2) {
        uint8_t helper[512]; size_t hl = strlen(hex) / 2;
        for (size_t i = 0; i < hl; i++) helper[i] = (uint8_t)(hexval(hex[2*i]) * 16 + hexval(hex[2*i+1]));
        uint32_t h[32], l[32];
        for (int i = 0; i < N; i++) if (scanf("%u", &h[i]) != 1) return 1;
        for (int i = 0; i < N; i++) if (scanf("%u", &l[i]) != 1) return 1;
        uint8_t key[32], fp[8]; int ne;
        int st = pufkey_reconstruct(helper, hl, h, l, N, key, fp, &ne);
        printf("%d %d ", st, ne);
        if (st == PUFKEY_OK) for (int i = 0; i < 8; i++) printf("%02x", fp[i]);
        else printf("-");
        printf("\n");
    }
    return 0;
}
