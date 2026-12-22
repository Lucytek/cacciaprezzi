"""Crea le icone PNG (etichetta del prezzo, come icon.svg) senza librerie esterne."""
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "static" / "icons"
IPHONE_ICON = OUT.parent.parent / "iphone/ios/App/App/Assets.xcassets/AppIcon.appiconset/AppIcon-512@2x.png"
BG = (0x0F, 0x6E, 0x56)
FG = (255, 255, 255)
TAG = [(96, 256), (192, 144), (416, 144), (416, 368), (192, 368)]  # coordinate 0..512
HOLE = (200, 256, 34)


def in_poly(x, y, pts):
    inside = False
    j = len(pts) - 1
    for i in range(len(pts)):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def shape(x, y):
    hx, hy, hr = HOLE
    return in_poly(x, y, TAG) and (x - hx) ** 2 + (y - hy) ** 2 > hr * hr


def rounded(x, y, r=112, s=512):
    cx = min(max(x, r), s - r)
    cy = min(max(y, r), s - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def png(size, path, round_corners=True, ss=3, alpha=True):
    rows = []
    k = 512 / size
    for j in range(size):
        row = bytearray([0])
        for i in range(size):
            # supercampionamento per bordi morbidi
            fg = bg = 0
            for a in range(ss):
                for b in range(ss):
                    x, y = (i + (a + 0.5) / ss) * k, (j + (b + 0.5) / ss) * k
                    if round_corners and not rounded(x, y):
                        continue
                    if shape(x, y):
                        fg += 1
                    else:
                        bg += 1
            n = ss * ss
            cov = fg + bg
            if cov == 0:
                row += bytes((0, 0, 0, 0))
                continue
            t = fg / cov
            px = [round(BG[c] * (1 - t) + FG[c] * t) for c in range(3)]
            row += bytes((*px, round(255 * cov / n)) if alpha else px)
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6 if alpha else 2, 0, 0, 0)) \
        + chunk(b"IDAT", raw) + chunk(b"IEND", b"")
    path.write_bytes(data)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    png(192, OUT / "icon-192.png")
    png(512, OUT / "icon-512.png", round_corners=False)  # maskable: il sistema arrotonda da solo
    png(180, OUT / "apple-touch-icon.png", round_corners=False)
    if IPHONE_ICON.parent.exists():
        png(1024, IPHONE_ICON, round_corners=False, alpha=False)  # Apple non accetta la trasparenza
    print("icone create")
