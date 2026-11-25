"""Line breaks that show the most recurrence: the dynamic programme of the
paper. Rows are left-aligned; only elements in the same column of
consecutive rows touch, so the gain of a row depends on the row before."""
import numpy as np
from numba import njit


@njit(cache=True)
def _best(R, n, L, price):
    """R[d][i] = number of j < i with j related to j + d."""
    G = np.full((n + 1, L + 1), -1e15)  # G[e, l]: rows end at e, the last is l long
    B = np.zeros((n + 1, L + 1), np.int32)
    for l in range(1, min(L, n) + 1):
        G[l, l] = 0.0
    for e in range(1, n + 1):
        for l in range(1, min(L, e) + 1):
            g = G[e, l]
            if g < -1e14:
                continue
            a = e - l
            for m in range(1, min(L, n - e) + 1):
                k = m if m < l else l
                u = R[l, a + k] - R[l, a]
                v = g + u - price
                if v > G[e + m, m]:
                    G[e + m, m] = v
                    B[e + m, m] = l
    return G, B


def optimal(related, n, longest, price=1.0):
    """(lengths of the rows, u - t) maximising u - price * t."""
    R = np.zeros((longest + 1, n + 1), np.int32)
    for d in range(1, longest + 1):
        hit = np.array([related(i, i + d) for i in range(n - d)] + [False] * d, dtype=np.int32)
        R[d, 1:] = np.cumsum(hit)
    G, B = _best(R, n, longest, price)
    l = int(np.argmax(G[n]))
    value, e, out = float(G[n, l]), n, []
    while e > 0:
        out.append(l)
        e, l = e - l, int(B[e, l])
    return out[::-1], value
