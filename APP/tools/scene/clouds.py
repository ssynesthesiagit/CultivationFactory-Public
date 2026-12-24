"""Draws the one ground that is no photograph: a sea of clouds seen from above, tiling. python clouds.py <downloads>"""
import subprocess
import sys
from pathlib import Path

import numpy as np

N, rng = 512, np.random.default_rng(7)
at = np.stack(np.meshgrid(np.arange(N), np.arange(N)), -1) / N


def puffs(count, small, large):
    """Round heads of cloud, each a dome; the highest one shows."""
    high = np.zeros((N, N))
    for (x, y), r in zip(rng.random((count, 2)), rng.uniform(small, large, count)):
        d = np.abs(at - (x, y)); d = np.hypot(*np.moveaxis(np.minimum(d, 1 - d), -1, 0)) / r
        high = np.maximum(high, r * np.sqrt(np.clip(1 - d * d, 0, None)))
    return high


def soft(a, r):
    f = np.fft.fftfreq(N) * 1024
    return np.fft.ifft2(np.fft.fft2(a) * np.exp(-2 * (np.pi * r / 1024) ** 2 * (f[:, None] ** 2 + f ** 2))).real


banks = soft(puffs(26, .10, .2), 26)
high = 1.5 * banks + .9 * soft(puffs(170, .03, .085), 7) * (.35 + banks / banks.max()) + .5 * soft(puffs(900, .012, .032), 3) * (.2 + banks / banks.max())
high = soft((high - high.min()) / np.ptp(high), 2)
slope = lambda axis: (np.roll(high, -1, axis) - np.roll(high, 1, axis)) * N * .16
nx, ny = -slope(1), slope(0)
long = np.sqrt(nx ** 2 + ny ** 2 + 1)
light = np.clip(high * 1.25, 0, 1)[..., None]
white = (1 - light) * (.30, .42, .56) + light * (.93, .94, .95)
out = Path(sys.argv[1]) / "clouds"
out.mkdir(exist_ok=True)
save = lambda a, name: subprocess.run(["magick", "-size", f"{N}x{N}", "-depth", "8", "rgb:-", "-quality", "95", out / name], input=(np.clip(a, 0, 1) * 255).astype(np.uint8).tobytes(), check=True)
save(white, "diff.jpg")
save(np.stack([nx / long, ny / long, 1 / long], -1) * .5 + .5, "nor.jpg")
save(np.repeat(high[..., None], 3, -1), "disp.jpg")
