"""
process_images.py

Normalises hero token images for use in the web frontend.

For each <name>.png in images/:
  1. Remove background (white, checkerboard/transparent, or solid colour)
     by flood-filling from all four corners with a colour tolerance.
  2. Crop tightly to the circle (auto-detect bounding box of remaining pixels).
  3. Apply a circular clip mask so any protruding weapon edges are removed.
  4. Resize to OUTPUT_SIZE x OUTPUT_SIZE with smooth anti-aliasing.
  5. Save to frontend/public/images/<name>.png as RGBA PNG.
"""

import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageOps

INPUT_DIR  = Path("images")
OUTPUT_DIR = Path("frontend/public/images")
OUTPUT_SIZE = 56          # px — fits comfortably inside the 60px cell
BG_TOLERANCE = 40         # colour distance threshold for background removal

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

HERO_NAMES = [
    # Heroes
    "warrior", "paladin", "rogue", "ranger", "mage", "priest",
    # Bosses
    "como", "sael",
    # Minions
    "elemental", "doomguard",
    # Terrain
    "collapse", "lava",
    # Markers
    "blizzard",
    # Playtest heroes (+ the Warlock's pet) and planned ones
    "shaman", "warlock", "voidwalker", "arcanist", "huntress",
    "druid", "druid_warden", "druid_predator", "druid_challenger",
    # Blazing Ramparts
    "ssevatis", "cult_ironscale", "cult_emberguard", "cult_archer", "cult_pyromancer",
    "cult_assassin", "cult_legionnaire",
    "rampart_gate", "fireball_marker", "burning",
    # Aveliss
    "aveliss", "consort", "spirit", "death_bolt",
    # Mr. Smite (tutorial)
    "smite",
    # Darkstar (experimental)
    "darkstar", "black_hole", "shooting_star", "falling_star", "solar_flare",
    # Sa'el / Comorragh markers
    "frost_tomb", "ice_marker", "meteor_marker",
    # Across the Wall
    "bonfazz", "beast_bladestorm", "beast_axefiend", "beast_ashwalker",
    "beast_flamecaller", "beast_stalker", "beast_scout", "firestorm_marker",
    # 2x2 dragons (drawn across 2x2 cells, so processed at LARGE_SIZE below)
    "variel", "sael_dragon", "como_large", "aveliss_large",
]

# Tokens drawn larger than one cell (2x2 figures) get a bigger output so they stay sharp.
LARGE_SIZE = 120
LARGE_NAMES = {"variel", "sael_dragon", "como_large", "aveliss_large"}
SOURCES = {"como_large": "como", "aveliss_large": "aveliss", "spirit": "consort"}  # made from another token's art
GHOSTS = {"spirit"}  # recoloured a pale green


def colour_distance(c1, c2):
    """Euclidean distance between two RGB tuples."""
    return sum((a - b) ** 2 for a, b in zip(c1[:3], c2[:3])) ** 0.5


def is_checkerboard_transparent(img: Image.Image) -> bool:
    """Return True if the image already has a real alpha channel with transparency."""
    if img.mode not in ("RGBA", "LA"):
        return False
    alpha = img.getchannel("A")
    # If any pixel is genuinely transparent, treat it as already-transparent
    return min(alpha.getdata()) < 200


def flood_fill_alpha(img: Image.Image, tolerance: int) -> Image.Image:
    """
    Remove background by sampling the colour at each corner and flood-filling
    outward from those corners. Works for white, pale-orange, or any solid BG.
    """
    rgba = img.convert("RGBA")
    w, h = rgba.size
    pixels = rgba.load()

    corners = [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]
    bg_colours = [pixels[cx, cy][:3] for cx, cy in corners]

    # Walk every pixel: if it matches any corner colour within tolerance, make transparent
    for y in range(h):
        for x in range(w):
            r, g, b, a = pixels[x, y]
            for bg in bg_colours:
                if colour_distance((r, g, b), bg) <= tolerance:
                    pixels[x, y] = (r, g, b, 0)
                    break

    return rgba


def apply_circle_mask(img: Image.Image) -> Image.Image:
    """
    Inscribe a circle in the image and make everything outside it transparent.
    Also applies a 1px feathered edge for a smoother look.
    """
    size = min(img.size)
    img = img.crop(((img.width - size) // 2, (img.height - size) // 2,
                    (img.width + size) // 2, (img.height + size) // 2))
    img = img.convert("RGBA")

    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.ellipse((1, 1, size - 2, size - 2), fill=255)
    # Slight blur for anti-aliased edge
    mask = mask.filter(ImageFilter.GaussianBlur(radius=1))

    result = img.copy()
    result.putalpha(mask)
    return result


def tight_crop(img: Image.Image) -> Image.Image:
    """Crop to the bounding box of non-transparent pixels."""
    bbox = img.getbbox()
    if bbox:
        return img.crop(bbox)
    return img


def process(name: str):
    src = INPUT_DIR / f"{SOURCES.get(name, name)}.png"
    if not src.exists():
        print(f"  SKIP  {src} not found")
        return

    img = Image.open(src)
    print(f"  {name}: {img.size} {img.mode}", end=" → ")

    # Step 1: ensure we have alpha / remove background
    if is_checkerboard_transparent(img):
        img = img.convert("RGBA")
    else:
        img = flood_fill_alpha(img, BG_TOLERANCE)

    # Step 2: crop tightly to visible content
    img = tight_crop(img)

    # Step 3: circular clip (removes protruding swords/daggers)
    img = apply_circle_mask(img)

    # Step 4: resize
    size = LARGE_SIZE if name in LARGE_NAMES else OUTPUT_SIZE
    img = img.resize((size, size), Image.LANCZOS)

    if name in GHOSTS:
        ghost = ImageOps.colorize(img.convert("L"), (10, 30, 22), (225, 255, 235), mid=(95, 175, 130))
        ghost.putalpha(img.getchannel("A"))
        img = ghost

    # Step 5: save
    dst = OUTPUT_DIR / f"{name}.png"
    img.save(dst, "PNG")
    print(f"{dst} ({size}x{size})")


if __name__ == "__main__":
    print(f"Output → {OUTPUT_DIR.resolve()}\n")
    for hero in HERO_NAMES:
        process(hero)
    print("\nDone.")
