"""Headerless, single-level block encoding for HPR's PC colour and mask data.

Fit a line to each block and evaluate the actual integer palette. Work in strips
so that temporary memory does not scale with the height of a large image.
"""
from __future__ import annotations

import numpy as np
from PIL import Image


_SHIFTS = np.arange(16, dtype=np.uint32) * 2
_ALPHA_SHIFTS = np.arange(16, dtype=np.uint64) * 3 + 16


def _expand(q, bits):
    return (q << (8 - bits)) | (q >> (2 * bits - 8))


def _solid_endpoints(bits):
    """Represent a solid colour by an interpolant instead of truncating to RGB565."""
    q = np.arange(1 << bits, dtype=np.int32)
    a = _expand(q[:, None], bits)
    b = _expand(q[None, :], bits)
    error = (2*a+b)//3 - np.arange(256, dtype=np.int32)[:, None, None]
    # On ties prefer a short span, so hardware interpolation rounding matters less.
    score = np.abs(error) * 65536 + (a-b)**2
    best = score.reshape(256, -1).argmin(axis=1)
    return np.divmod(best.astype(np.int32), len(q))


_SOLID = {bits: _solid_endpoints(bits) for bits in (5, 6)}


def _blocks(image: Image.Image, top: int, bottom: int):
    a = np.asarray(image.crop((0, top, image.width, bottom)))
    h, w = a.shape[:2]
    if w % 4 or h % 4:
        a = np.pad(a, ((0, -h % 4), (0, -w % 4)) + ((0, 0),)*(a.ndim-2), mode="edge")
    # Channel-major storage keeps dot products and reductions contiguous.
    return a.reshape(a.shape[0]//4, 4, a.shape[1]//4, 4, -1).transpose(
        4, 0, 2, 1, 3).reshape(-1, a.shape[0]*a.shape[1]//16, 16)


def _dot(a, b):
    return np.einsum("ij,ij->i", a, b)


def _rgb565(rgb):
    return (rgb[0] << 11) | (rgb[1] << 5) | rgb[2]


def _candidate(pixels, lo, hi):
    """Assign the nearest decoded colour, keeping equal endpoints opaque."""
    a, b = _rgb565(lo), _rgb565(hi)
    left = [_expand(x, bits) for x, bits in zip(lo, (5, 6, 5))]
    right = [_expand(x, bits) for x, bits in zip(hi, (5, 6, 5))]
    best = None
    indices = np.zeros(pixels[0].shape, dtype=np.uint32)
    for code in (0, 1, 2, 3):
        error = 0
        for src, x, y in zip(pixels, left, right):
            c = (x if code == 0 else y if code == 1 else
                 (2*x+y)//3 if code == 2 else (x+2*y)//3)
            error = error + (src - c[:, None])**2
        if best is None:
            best = error
        else:
            indices[error < best] = code
            np.minimum(best, error, out=best)
    flip = a < b
    indices ^= flip[:, None]
    bits = np.bitwise_or.reduce(indices << _SHIFTS, axis=1)
    return np.maximum(a,b) | (np.minimum(a,b)<<16), bits


def _quantise(start, end, bits, counts, totals):
    """Try neighbouring quantised pairs, including integer interpolation rounding.

    For fixed selectors the sum of x² is constant. Evaluating just n*c²-2*c*sum(x)
    for each decoded level c avoids visiting every texel for each combination.
    """
    limit = (1 << bits) - 1
    first = (start.clip(0, 255) * (limit/255)).astype(np.int32)
    last = (end.clip(0, 255) * (limit/255)).astype(np.int32)
    q0, q1 = first, last
    best = np.inf
    for a in (first, np.minimum(first+1, limit)):
        for b in (last, np.minimum(last+1, limit)):
            x, y = _expand(a, bits), _expand(b, bits)
            palette = x, (2*x+y)//3, (x+2*y)//3, y
            score = sum(c * (n*c - 2*total) for c, n, total in zip(palette, counts, totals))
            use = score < best
            q0, q1 = np.where(use, a, q0), np.where(use, b, q1)
            best = np.minimum(score, best)
    return q0, q1


def _colours(pixels, alpha):
    """Project onto a local colour axis and fit RGB to four palette levels."""
    if alpha is None:
        visible = None
        low = pixels.min(axis=2)
        high = pixels.max(axis=2)
    else:
        visible = alpha != 0
        # In fully transparent blocks keep the input's extended edge colours.
        visible[~visible.any(axis=1)] = True
        low = np.where(visible, pixels, 255).min(axis=2)
        high = np.where(visible, pixels, 0).max(axis=2)
    span = high - low
    flat = ~span.any(axis=0)
    result = np.empty((len(flat), 2), dtype="<u4")
    if flat.any():
        pairs = [_SOLID[bits] for bits in (5, 6, 5)]
        a, b = (_rgb565([pair[k][channel[flat]] for pair, channel in zip(pairs,low)])
                for k in (0, 1))
        result[flat, 0] = np.maximum(a, b) | (np.minimum(a, b) << 16)
        result[flat, 1] = np.where(a == b, 0, np.where(a > b, 0xAAAAAAAA, 0xFFFFFFFF))
        if flat.all():
            return result
        pixels, span, low = (p[:, ~flat] for p in (pixels, span, low))
        if visible is not None:
            visible = visible[~flat]
    # Start at the largest range. One covariance iteration also captures
    # correlated channels (including colour gradients with opposite slopes).
    axis = span.argmax(axis=0)
    ids = np.arange(len(axis))
    rank = pixels[axis,ids].astype(np.float32) - low[axis,ids,None]
    if visible is None:
        rank -= rank.mean(axis=1)[:, None]
    else:
        rank[~visible] = 0
        rank -= (rank.sum(axis=1)/visible.sum(axis=1))[:, None]
        rank[~visible] = 0
    channels = pixels.astype(np.float32)
    rank = sum(_dot(rank, src)[:, None] * src for src in channels)
    if visible is not None:
        # Duplicating a visible projection leaves the min and max unchanged.
        rank = np.where(visible, rank, rank[ids, visible.argmax(axis=1), None])
    rank -= rank.min(axis=1)[:, None]
    rank *= 3 / rank.max(axis=1)[:, None]
    levels = np.rint(rank)
    if visible is None:
        n, s, ss = 16, levels.sum(axis=1), _dot(levels, levels)
    else:
        n = visible.sum(axis=1,dtype=np.float32)
        levels[~visible] = 0
        s, ss = levels.sum(axis=1), _dot(levels, levels)
    denom = 1/(n*ss - s*s)
    bins = [(levels == j).astype(np.float32) for j in range(4)]
    if visible is not None:
        bins[0][~visible] = 0
    counts = [mask.sum(axis=1) for mask in bins]
    lo, hi = [], []
    for values, bits in zip(channels, (5, 6, 5)):
        if visible is not None:
            values[~visible] = 0
        total = values.sum(axis=1)
        slope = (n*_dot(values, levels) - total*s)*denom
        start = (total-s*slope)/n
        totals = [_dot(mask, values) for mask in bins]
        a, b = _quantise(start, start+3*slope, bits, counts, totals)
        lo.append(a)
        hi.append(b)
    result[~flat, 0], result[~flat, 1] = _candidate(pixels, lo, hi)
    return result


def _scalar(values, first, last, steps, *, special=False):
    """Nearest actual scalar palette value for each texel of a BC1 or BC3 ramp."""
    error = np.full(values.shape, 65536, dtype=np.int32)
    codes = np.zeros_like(values, dtype=np.uint32)
    for pos in range(steps+1+2*special):
        if pos <= steps:
            sample = ((steps-pos)*first + pos*last)//steps
            delta = values - sample[:,None]
            code = 0 if pos == 0 else 1 if pos == steps else pos+1
        else:
            code = pos
            delta = values - (0 if pos == 6 else 255)
        diff = delta*delta
        codes[diff < error] = code
        np.minimum(error, diff, out=error)
    return error.sum(axis=1), codes


def _alpha(values):
    values = values.astype(np.int32)
    low, high = values.min(axis=1), values.max(axis=1)
    cost, indices = _scalar(values, high, low, 7)
    # BC3's six-interpolant mode reserves separate entries for 0 and 255.
    for a,b in [(low, high),
                (np.where(values==0,255,values).min(axis=1),
                 np.where(values==255,0,values).max(axis=1))]:
        error, codes = _scalar(values,a,b,5,special=True)
        use = (a<=b) & (error<cost)
        high, low = np.where(use,a,high), np.where(use,b,low)
        indices[use], cost[use] = codes[use], error[use]
    bits = np.bitwise_or.reduce(indices << _ALPHA_SHIFTS, axis=1)
    return bits | (high + (low << 8)).astype("<u8")


def _control(channel):
    """TEX M encodes alpha in green, with red 0 and blue 255 throughout."""
    values = channel.astype(np.int32)
    low, high = values.min(axis=1), values.max(axis=1)
    q0 = (high*63 + 127)//255
    q1 = (low*63 + 127)//255
    error, indices = _scalar(values,_expand(q0,6),_expand(q1,6),3)
    for dx,dy in [(1,0), (0,-1), (-1,0), (0,1), (1,-1), (-1,1)]:
        hi = np.where(high==255,63,((high*63 + 127)//255 + dx).clip(0,63))
        lo = np.where(low==0,0,((low*63 + 127)//255 + dy).clip(0,63))
        cost, codes = _scalar(values,_expand(hi,6),_expand(lo,6),3)
        use = (hi>lo) & (cost<error)
        q0[use], q1[use] = hi[use], lo[use]
        indices[use], error[use] = codes[use], cost[use]
    out = np.empty((len(values),2),dtype="<u4")
    out[:,0] = (q0<<5) | (q1<<21) | 0x001F001F
    out[:,1] = np.bitwise_or.reduce(indices << _SHIFTS,axis=1)
    return out


def _strips(image):
    rows = max(4, 4*(16384//((image.width+3)//4)))
    for top in range(0, image.height, rows):
        yield top, min(top+rows, image.height)


def encode_control(channel: Image.Image) -> bytes:
    if channel.mode != "L":
        raise ValueError("透明控制图需要单通道灰度图")
    return b"".join(_control(_blocks(channel, *region)[0]).tobytes() for region in _strips(channel))


def encode_bc1(image: Image.Image, *, coverage: Image.Image | None = None) -> bytes:
    """Opaque BC1. Optional coverage is the paired decal mask, not a BC1 cut-out."""
    if coverage is not None and (coverage.size != image.size or coverage.mode != "L"):
        raise ValueError("贴图与透明控制图不匹配")
    if image.mode != "RGB":
        image = image.convert("RGB")
    output = bytearray()
    for region in _strips(image):
        alpha = None if coverage is None else _blocks(coverage,*region)[0]
        blocks = _colours(_blocks(image,*region), alpha)
        output.extend(blocks.tobytes())
    return bytes(output)


def encode_bc3(image: Image.Image) -> bytes:
    """BC3 for TEX icons and coverage masks, including the final 1×1 mip."""
    if image.mode != "RGBA":
        image = image.convert("RGBA")
    output = bytearray()
    for region in _strips(image):
        pixels = _blocks(image,*region)
        blocks = np.empty((pixels.shape[1], 4),dtype="<u4")
        blocks[:,:2] = _alpha(pixels[3]).view("<u4").reshape(-1,2)
        blocks[:,2:] = _colours(pixels[:3],pixels[3])
        output.extend(blocks.tobytes())
    return bytes(output)
