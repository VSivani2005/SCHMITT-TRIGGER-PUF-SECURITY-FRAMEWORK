"""Binary BCH codes, primitive length n = 2^m - 1, designed distance 2t+1.
Reference implementation; firmware/common/pufkey.c mirrors decode() exactly.

Polynomials over GF(2) are Python ints (bit i = coefficient of x^i).
Codewords are systematic: positions 0..n-k-1 parity, n-k..n-1 message.
Shortening to length L keeps positions 0..L-1 (the high positions are zero).
"""
PRIM_POLY = {5: 0x25, 6: 0x43, 7: 0x89, 8: 0x11D}


class GF:
    def __init__(self, m):
        self.m, self.n = m, (1 << m) - 1
        self.exp = [0] * (2 * self.n)
        self.log = [0] * (self.n + 1)
        x = 1
        for i in range(self.n):
            self.exp[i] = x
            self.log[x] = i
            x <<= 1
            if x & (1 << m):
                x ^= PRIM_POLY[m]
        for i in range(self.n, 2 * self.n):
            self.exp[i] = self.exp[i - self.n]

    def mul(self, a, b):
        if a == 0 or b == 0:
            return 0
        return self.exp[self.log[a] + self.log[b]]

    def inv(self, a):
        return self.exp[(self.n - self.log[a]) % self.n]

    def pow_a(self, e):
        return self.exp[e % self.n]


def _pmul2(a, b):
    """Multiply polynomials over GF(2)."""
    r = 0
    while b:
        if b & 1:
            r ^= a
        a <<= 1
        b >>= 1
    return r


def _pmod2(a, g):
    dg = g.bit_length() - 1
    while a and a.bit_length() - 1 >= dg:
        a ^= g << (a.bit_length() - 1 - dg)
    return a


class BCH:
    def __init__(self, m, t):
        self.gf = GF(m)
        self.m, self.t, self.n = m, t, self.gf.n
        g, used = 1, set()
        for i in range(1, 2 * t + 1):
            if i in used:
                continue
            coset, c = [], i
            while c not in coset:
                coset.append(c)
                c = (c * 2) % self.n
            used.update(coset)
            # minimal polynomial prod (x - a^c), coefficients in GF(2^m)
            poly = [1]
            for c in coset:
                root = self.gf.pow_a(c)
                new = [0] * (len(poly) + 1)
                for j, co in enumerate(poly):
                    new[j + 1] ^= co
                    new[j] ^= self.gf.mul(co, root)
                poly = new
            assert all(x in (0, 1) for x in poly), "minimal polynomial not binary"
            g = _pmul2(g, sum(1 << j for j, co in enumerate(poly) if co))
        self.g = g
        self.nk = g.bit_length() - 1          # n - k (parity bits)
        self.k = self.n - self.nk
        if self.k <= 0:
            raise ValueError(f"BCH(m={m}, t={t}) has no message bits")

    # -------------------------------------------------------------- encode
    def encode(self, msg_bits):
        """msg_bits: int with up to k bits -> codeword int (n bits)."""
        shifted = msg_bits << self.nk
        return shifted ^ _pmod2(shifted, self.g)

    # -------------------------------------------------------------- decode
    def syndromes(self, r):
        gf, S = self.gf, []
        for j in range(1, 2 * self.t + 1):
            s, i, x = 0, 0, r
            while x:
                if x & 1:
                    s ^= gf.pow_a(i * j)
                x >>= 1
                i += 1
            S.append(s)
        return S

    def decode(self, r, length=None):
        """Correct up to t errors. Returns (codeword, n_errors) or (None, -1).
        `length` = shortened length L: an error located at >= L is a failure."""
        gf = self.gf
        S = self.syndromes(r)
        if not any(S):
            return r, 0
        # Berlekamp-Massey
        C, B = [1] + [0] * (2 * self.t), [1] + [0] * (2 * self.t)
        L, mshift, b = 0, 1, 1
        for nidx in range(2 * self.t):
            d = S[nidx]
            for i in range(1, L + 1):
                d ^= gf.mul(C[i], S[nidx - i])
            if d == 0:
                mshift += 1
            elif 2 * L <= nidx:
                T = C[:]
                coef = gf.mul(d, gf.inv(b))
                for i in range(len(C) - mshift):
                    C[i + mshift] ^= gf.mul(coef, B[i])
                L, B, b, mshift = nidx + 1 - L, T, d, 1
            else:
                coef = gf.mul(d, gf.inv(b))
                for i in range(len(C) - mshift):
                    C[i + mshift] ^= gf.mul(coef, B[i])
                mshift += 1
        if L > self.t:
            return None, -1
        # Chien search: error at i if Lambda(a^-i) = 0
        pos = []
        for i in range(self.n):
            v = 0
            for j in range(L + 1):
                if C[j]:
                    v ^= gf.mul(C[j], gf.pow_a(-i * j))
            if v == 0:
                pos.append(i)
        if len(pos) != L:
            return None, -1
        if length is not None and any(p >= length for p in pos):
            return None, -1
        for p in pos:
            r ^= 1 << p
        return r, L
