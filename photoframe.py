#!/usr/bin/env python3
"""Away-screen photo frame.

Each photo becomes 2 px greyscale pixel art that builds itself out of falling
10 px tiles, grouped into four-tile pieces that fit together exactly. The
finished photo holds, drains out of the bottom, and the next one builds.

Only the falling pieces change from frame to frame, so a frame touches a few
hundred rows at most (fb.write565 only sends rows that changed).

    photoframe.py PHOTO OUT.gif [--speedup N]   render one build as a GIF and print SPI cost
"""
import argparse
import glob
import heapq
import logging
import os
import random

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from fb import to565

W, H = 320, 480
TILE = 10
COLS, ROWS = W // TILE, H // TILE
FALL_SPEED = 240          # px/s
CLEAR_SECONDS = 30        # draining one photo out of the bottom
GAP_SECONDS = 2           # black between photos
EXTS = (".jpg", ".jpeg", ".png", ".webp")

log = logging.getLogger("photoframe")


# --- Image --------------------------------------------------------------------

def pixelate(path, pixel=2, greys=16, focus=0.35):
    """Portrait-crop, greyscale, contrast-stretch and quantise a photo to a pixel-art RGB565 frame."""
    with Image.open(path) as im:
        im.draft("L", (W * 2, H * 2))  # JPEGs decode at reduced size: much faster on the Pi
        g = ImageOps.exif_transpose(im).convert("L")
    g = ImageOps.fit(g, (W, H), Image.LANCZOS, centering=(0.5, focus))
    g = ImageOps.autocontrast(g, cutoff=1)
    g = g.filter(ImageFilter.UnsharpMask(radius=1, percent=60, threshold=3))  # stronger leaves a halo
    g = g.resize((W // pixel, H // pixel), Image.BOX)  # BOX, not LANCZOS: no ringing at edges
    step = 255 / (greys - 1)
    g = g.point(lambda v: round(v / step) * step)
    return to565(g.resize((W, H), Image.NEAREST))


# --- Pieces -------------------------------------------------------------------

def _variants(cells):
    """Every rotation and mirror image of a shape, each normalised to start at (0, 0)."""
    seen = set()
    for flip in (1, -1):
        pts = [(r, c * flip) for r, c in cells]
        for _ in range(4):
            pts = [(c, -r) for r, c in pts]
            r0, c0 = min(r for r, _ in pts), min(c for _, c in pts)
            seen.add(tuple(sorted((r - r0, c - c0) for r, c in pts)))
    return sorted(seen)


TETROMINOES = [_variants(s) for s in (
    [(0, 0), (0, 1), (0, 2), (0, 3)],  # I
    [(0, 0), (0, 1), (1, 0), (1, 1)],  # O
    [(0, 0), (0, 1), (0, 2), (1, 1)],  # T
    [(0, 1), (0, 2), (1, 0), (1, 1)],  # S, Z
    [(0, 0), (1, 0), (2, 0), (2, 1)],  # L, J
)]
# Only used where no four-tile piece fits.
FILLERS = [v for s in ([(0, 0), (0, 1), (0, 2)], [(0, 0), (1, 0), (1, 1)], [(0, 0), (0, 1)], [(0, 0)])
           for v in _variants(s)]


def _place(owner, shape, r, c):
    """Cells of shape with its first cell in fill order (lowest row, then leftmost) at (r, c), if all free."""
    ar = max(sr for sr, _ in shape)
    ac = min(sc for sr, sc in shape if sr == ar)
    cells = [(r + sr - ar, c + sc - ac) for sr, sc in shape]
    if all(0 <= y < ROWS and 0 <= x < COLS and owner[y, x] < 0 for y, x in cells):
        return cells
    return None


def tile(rng):
    """Cover the grid with random pieces, filling from the bottom row up. Returns (pieces, owner grid)."""
    owner = np.full((ROWS, COLS), -1)
    pieces = []
    for r in range(ROWS - 1, -1, -1):
        for c in range(COLS):
            if owner[r, c] >= 0:
                continue
            kinds = rng.sample(TETROMINOES, len(TETROMINOES))
            shapes = [v for k in kinds for v in rng.sample(k, len(k))] + FILLERS
            cells = next(cells for s in shapes if (cells := _place(owner, s, r, c)))
            for y, x in cells:
                owner[y, x] = len(pieces)
            pieces.append(cells)
    return pieces, owner


def drop_order(pieces, owner):
    """An order in which every piece falls past empty cells only: each piece comes after all the
    pieces below it in its columns. Ties go to the lowest. Interlocked pieces (rare) are forced."""
    n = len(pieces)
    below = [set() for _ in range(n)]
    for c in range(COLS):
        for r in range(ROWS - 1):
            up, down = owner[r, c], owner[r + 1, c]
            if up != down:
                below[up].add(down)
    waiting = [len(b) for b in below]
    unlocks = [[] for _ in range(n)]
    for i, b in enumerate(below):
        for j in b:
            unlocks[j].append(i)
    ready = [i for i in range(n) if not waiting[i]]
    heapq.heapify(ready)
    placed, order = [False] * n, []
    while len(order) < n:
        i = heapq.heappop(ready) if ready else next(k for k in range(n) if not placed[k])
        if placed[i]:
            continue
        placed[i] = True
        order.append(i)
        for k in unlocks[i]:
            waiting[k] -= 1
            if waiting[k] == 0 and not placed[k]:
                heapq.heappush(ready, k)
    return [pieces[i] for i in order]


# --- Animation ----------------------------------------------------------------

class Piece:
    def __init__(self, cells):
        self.cells = cells
        self.top = min(r for r, _ in cells) * TILE
        self.bottom = (max(r for r, _ in cells) + 1) * TILE


class PhotoFrame:
    """Call frame(t) with a monotonic time; it returns (RGB565 frame, seconds until the next frame)."""

    def __init__(self, cfg, here, fps=15):
        a = cfg.get("away", {})
        self.dir = os.path.join(here, a.get("photos_dir", "photos"))
        self.build_s = a.get("build_seconds", 150)
        self.hold_s = a.get("hold_minutes", 10) * 60
        self.pixel, self.greys = a.get("pixel", 2), a.get("greys", 16)
        self.dt = 1 / fps
        self.rng = random.Random()
        self.deck, self.last = [], None
        self.phase = None

    def photos(self):
        return sorted(p for p in glob.glob(os.path.join(self.dir, "*")) if p.lower().endswith(EXTS))

    def _next_photo(self):
        """Shuffled deck: every photo once per round, reshuffled each round, never the same one twice in a row."""
        photos = self.photos()
        self.deck = [p for p in self.deck if p in photos]  # drop photos deleted since the shuffle
        if not self.deck:
            self.deck = self.rng.sample(photos, len(photos))
            if len(photos) > 1 and self.deck[0] == self.last:
                self.deck.append(self.deck.pop(0))
        self.last = self.deck.pop(0)
        return self.last

    def start(self, t, path=None):
        """Begin building the next photo (rescans the folder, so new photos are picked up)."""
        if path is None:
            path = self._next_photo()
        log.info("building %s", os.path.basename(path))
        self.target = pixelate(path, self.pixel, self.greys)
        pieces, owner = tile(self.rng)
        self.pieces = [Piece(c) for c in drop_order(pieces, owner)]
        self.canvas = np.zeros((H, W), dtype=np.uint16)
        self.phase, self.t0, self.next, self.flying = "build", t, 0, []
        self.interval = self.build_s / len(self.pieces)

    def _paste(self, frame, p, dy):
        for r, c in p.cells:
            y0, x0 = r * TILE, c * TILE
            a, b = max(0, y0 + dy), min(H, y0 + dy + TILE)
            if a < b:
                frame[a:b, x0:x0 + TILE] = self.target[a - dy:b - dy, x0:x0 + TILE]

    def _launch(self, t, interval):
        while self.next < len(self.pieces) and self.t0 + self.next * interval <= t:
            self.flying.append((self.pieces[self.next], self.t0 + self.next * interval))
            self.next += 1

    def frame(self, t):
        if self.phase is None:
            self.start(t)

        if self.phase == "build":
            self._launch(t, self.interval)
            frame, still = self.canvas.copy(), []
            for p, launched in self.flying:
                dy = min(0, int(FALL_SPEED * (t - launched)) - p.bottom)  # starts just above the screen
                if dy == 0:
                    self._paste(self.canvas, p, 0)
                    self._paste(frame, p, 0)
                else:
                    self._paste(frame, p, dy)
                    still.append((p, launched))
            self.flying = still
            if self.next == len(self.pieces) and not still:
                self.phase, self.t0 = "hold", t
            return frame, self.dt

        if self.phase == "hold":
            if t - self.t0 >= self.hold_s:
                self.phase, self.t0, self.next, self.flying = "clear", t, 0, []
            return self.canvas, 1.0

        if self.phase == "clear":
            interval = CLEAR_SECONDS / len(self.pieces)
            before = self.next
            self._launch(t, interval)
            for p, _ in self.flying[len(self.flying) - (self.next - before):]:
                for r, c in p.cells:  # lift it off the canvas; it now falls on its own
                    self.canvas[r * TILE:(r + 1) * TILE, c * TILE:(c + 1) * TILE] = 0
            frame, still = self.canvas.copy(), []
            for p, launched in self.flying:
                dy = int(FALL_SPEED * (t - launched))
                if p.top + dy < H:
                    self._paste(frame, p, dy)
                    still.append((p, launched))
            self.flying = still
            if self.next == len(self.pieces) and not still:
                self.phase, self.t0 = "gap", t
            return frame, self.dt

        if t - self.t0 >= GAP_SECONDS:  # gap
            self.start(t)
        return self.canvas, 0.5


# --- Preview ------------------------------------------------------------------

def preview(photo, out, speedup):
    """Simulate one build at the real frame rate, save every speedup-th frame as a GIF and
    estimate how long each frame would take to send over SPI."""
    ms_per_row = 150 / H  # a full frame is ~150 ms at 16 MHz
    pf = PhotoFrame({"away": {"hold_minutes": 0.05}}, os.path.dirname(os.path.abspath(photo)))
    pf.start(0.0, photo)
    log.info("%d pieces (%d smaller fillers)", len(pf.pieces), sum(len(p.cells) < 4 for p in pf.pieces))
    prev, t, frames, rows = np.zeros((H, W), dtype=np.uint16), 0.0, [], []
    while pf.phase in ("build", "hold") and t < 600:
        arr, _ = pf.frame(t)
        rows.append(int((arr != prev).any(axis=1).sum()))
        prev = arr.copy()
        if len(rows) % speedup == 0:
            frames.append(Image.fromarray((((arr >> 5) & 0x3F) << 2).astype(np.uint8)))
        t += pf.dt
    build = np.array(rows[1:])  # frame 0 is the switch to black
    print(f"build took {t:.0f} s simulated, {len(rows)} frames at {1 / pf.dt:.0f} fps")
    print(f"rows changed per frame: mean {build.mean():.0f}, p95 {np.percentile(build, 95):.0f}, "
          f"max {build.max()}  ->  SPI ~{build.mean() * ms_per_row:.0f} ms mean, "
          f"{np.percentile(build, 95) * ms_per_row:.0f} ms p95 (budget {pf.dt * 1000:.0f} ms)")
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=int(pf.dt * 1000), loop=0,
                   optimize=True)
    for k, frac in enumerate((0.15, 0.4, 0.7, 1.0)):
        frames[min(len(frames) - 1, int(frac * (len(frames) - 1)))].save(
            os.path.splitext(out)[0] + f"-{k}.png")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("photo")
    ap.add_argument("out")
    ap.add_argument("--speedup", type=int, default=4, help="keep every Nth frame in the GIF")
    args = ap.parse_args()
    preview(args.photo, args.out, args.speedup)
