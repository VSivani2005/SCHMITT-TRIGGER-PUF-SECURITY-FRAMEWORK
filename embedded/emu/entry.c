/* Bare-metal entry for emulating pufkey_reconstruct on a Cortex-M0+.
 * The host writes an `args` block into RAM, calls emu_entry(&args), and
 * reads the results back. memcpy/memset/strlen are provided here because
 * the image is linked without a C library. */
#include <stdint.h>
#include <stddef.h>
#include "pufkey.h"

void *memcpy(void *d, const void *s, size_t n) {
    uint8_t *a = d; const uint8_t *b = s;
    while (n--) *a++ = *b++;
    return d;
}
void *memset(void *d, int v, size_t n) {
    uint8_t *a = d;
    while (n--) *a++ = (uint8_t)v;
    return d;
}
size_t strlen(const char *s) {
    size_t n = 0;
    while (s[n]) n++;
    return n;
}

struct args {
    const uint8_t *helper; uint32_t helper_len;
    const uint32_t *sum_h; const uint32_t *sum_l; int32_t n_pins;
    uint8_t key[32]; uint8_t fp[8]; int32_t n_errors; int32_t status;
};

void emu_entry(struct args *a) {
    int ne = -1;
    a->status = pufkey_reconstruct(a->helper, a->helper_len, a->sum_h, a->sum_l, a->n_pins,
                                   a->key, a->fp, &ne);
    a->n_errors = ne;
}
