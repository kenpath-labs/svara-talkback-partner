"""Pack and unpack onnxruntime MatMulNBits weights in numpy. W is [N, K]: outputs by inputs."""
import numpy as np


def unpack(data, scales, zero_points, bits, block, K):
    N, blocks = data.shape[:2]
    per_byte = 8 // bits
    mask = (1 << bits) - 1
    q = np.stack([(data >> (bits * i)) & mask for i in range(per_byte)], -1).reshape(N, blocks, block)
    if zero_points is None:
        zp = np.full((N, blocks), 1 << (bits - 1), np.uint8)
    else:
        z = zero_points.reshape(N, -1)
        zp = np.stack([(z >> (bits * i)) & mask for i in range(per_byte)], -1).reshape(N, -1)[:, :blocks]
    W = (q.astype(np.float32) - zp[..., None]) * scales.reshape(N, blocks, 1)
    return W.reshape(N, -1)[:, :K]


def pack(q, bits):
    """q [N, blocks, block] uint8 levels -> [N, blocks, block * bits / 8]."""
    per_byte = 8 // bits
    q = q.reshape(*q.shape[:2], -1, per_byte).astype(np.uint8)
    out = np.zeros(q.shape[:3], np.uint8)
    for i in range(per_byte):
        out |= q[..., i] << (bits * i)
    return out


def pack_zero_points(zp, bits):
    per_byte = 8 // bits
    pad = -zp.shape[1] % per_byte
    zp = np.pad(zp, ((0, 0), (0, pad)))
    return pack(zp[:, None, :], bits)[:, 0].reshape(-1)


def fit_blocks(x, bits, importance=None, steps=24):
    """Scale and zero point per row of x [..., block] with the lowest (weighted) squared error."""
    levels = (1 << bits) - 1
    w = np.ones_like(x) if importance is None else np.broadcast_to(importance, x.shape)
    lo, hi = np.minimum(x.min(-1), 0), np.maximum(x.max(-1), 0)
    best = np.full(x.shape[:-1], np.inf, np.float32)
    scale, zero = np.ones_like(best), np.zeros_like(best)
    for f in np.linspace(0.4, 1.0, steps) if bits <= 4 else (1.0,):
        s = np.maximum((hi - lo) * f / levels, 1e-9)
        z = np.clip(np.round(-lo * f / s), 0, levels)
        q = np.clip(np.round(x / s[..., None]) + z[..., None], 0, levels) - z[..., None]
        s = np.maximum((w * x * q).sum(-1) / np.maximum((w * q * q).sum(-1), 1e-12), 1e-9)   # refit the scale
        err = (w * (x - s[..., None] * q) ** 2).sum(-1)
        better = err < best
        best = np.where(better, err, best)
        scale, zero = np.where(better, s, scale), np.where(better, z, zero)
    return scale.astype(np.float32), zero.astype(np.float32)


def gptq(W, H, bits, block=32, damp=0.03):
    """GPTQ: quantize column by column, pushing each column's error onto the columns not done yet.

    H is the [K, K] sum of x^T x over calibration inputs of this weight."""
    W, H = W.astype(np.float32).copy(), H.astype(np.float64).copy()
    N, K = W.shape
    H[np.diag_indices(K)] += damp * np.mean(np.diag(H)) + 1e-8
    importance = np.diag(H).astype(np.float32)
    U = np.linalg.cholesky(np.linalg.inv(H)).T.astype(np.float32)
    # inv(H) = L L^T with L lower; GPTQ needs the upper factor U with inv(H) = U^T U, which is L^T
    levels = (1 << bits) - 1
    q = np.empty((N, K), np.uint8)
    scale, zero = np.empty((N, K // block), np.float32), np.empty((N, K // block), np.float32)
    for b in range(K // block):
        a, e = b * block, (b + 1) * block
        s, z = fit_blocks(W[:, a:e], bits, importance[a:e])
        scale[:, b], zero[:, b] = s, z
        err = np.empty((N, block), np.float32)
        for j in range(a, e):
            q[:, j] = np.clip(np.round(W[:, j] / s) + z, 0, levels)
            err[:, j - a] = (W[:, j] - s * (q[:, j] - z)) / U[j, j]
            W[:, j + 1:e] -= err[:, j - a, None] * U[j, j + 1:e]
        W[:, e:] -= err @ U[a:e, e:]
    return pack(q.reshape(N, -1, block), bits), scale, pack_zero_points(zero.astype(np.uint8), bits)
