"""The SPI LCD's framebuffer, written through mmap.

fbtft's write() path marks the whole screen dirty on every call, so a small
ticker update would resend all 480 rows over SPI. Through mmap, deferred I/O
only resends the pages that were touched, so we also skip rows that did not
change.
"""
import glob
import mmap
import os

import numpy as np


def to565(img):
    a = np.asarray(img.convert("RGB"), dtype=np.uint16)
    return ((a[..., 0] & 0xF8) << 8) | ((a[..., 1] & 0xFC) << 3) | (a[..., 2] >> 3)


class Framebuffer:
    def __init__(self, name="fb_ili9486"):
        for sysdir in sorted(glob.glob("/sys/class/graphics/fb*")):
            try:
                with open(f"{sysdir}/name") as f:
                    if f.read().strip() == name:
                        break
            except OSError:
                continue
        else:
            raise RuntimeError(f"no framebuffer named {name}")

        def attr(key):
            with open(f"{sysdir}/{key}") as f:
                return f.read().strip()

        self.width, self.height = (int(v) for v in attr("virtual_size").split(","))
        if int(attr("bits_per_pixel")) != 16:
            raise RuntimeError("expected a 16 bpp (RGB565) framebuffer")
        self.stride = int(attr("stride"))
        self.fd = os.open("/dev/" + os.path.basename(sysdir), os.O_RDWR)
        self.mm = mmap.mmap(self.fd, self.stride * self.height, mmap.MAP_SHARED,
                            mmap.PROT_READ | mmap.PROT_WRITE)
        rows = np.frombuffer(self.mm, dtype="<u2").reshape(self.height, self.stride // 2)
        self.buf = rows[:, :self.width]

    def write565(self, y, arr):
        """Copy full-width rows to screen row y, touching only rows that differ."""
        changed = np.flatnonzero((arr != self.buf[y:y + arr.shape[0]]).any(axis=1))
        if changed.size:
            # Row by row, not first..last: several pieces falling at different heights
            # would otherwise resend everything between them.
            self.buf[y + changed] = arr[changed]

    def write(self, y, img):
        self.write565(y, to565(img))

    def clear(self):
        self.buf[:] = 0
