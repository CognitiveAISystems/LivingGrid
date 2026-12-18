"""Make the furniture sprites in `sprites/`: an image model draws each piece, this script turns it into a shade map.

usage: OPENAI_API_KEY=... python -m livinggrid.renderer.make_sprites RAW_DIR [name ...]

The model's pictures are kept in RAW_DIR, so a sprite is remade from its picture without a new request.
Each sprite is stored grey at PIXELS_PER_CELL pixels to a cell of its footprint, back up, with hard-edged alpha:
shade 128 is the piece's own colour, which the renderer swaps for the colour the asset has in the world.
"""

import base64
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

SPRITES = Path(__file__).parent / "sprites"
IMAGES_URL = "https://api.openai.com/v1/images/generations"
PIXELS_PER_CELL = 6
STYLE = (
    "Top-down orthographic view straight from above of {thing}. Furniture sprite for a 2D grid-world game: "
    "chunky low-resolution pixel art, about 16 pixels across, crisp hard-edged pixels, "
    "a small palette of 4 shades of {color} plus black, no anti-aliasing. "
    "The object's outline has proportions {w}:{d} (width:depth) and fills the whole canvas edge to edge. "
    "Only the furniture itself: nothing placed on it or around it, no plants, lamps, books, devices, rugs or decorations. "
    "The object stands on a solid flat pure {key} background that has no other colour, no floor, "
    "no shadow outside the object, no text, no perspective."
)
# The catalog's colour words in MiniGrid's spirit; grey is lighter than the walls, black lighter than the floor.
COLORS = {
    "red": "red #FF0000",
    "blue": "blue #4060FF",
    "purple": "purple #7027C3",
    "white": "white #E6E6E6",
    "grey": "light grey #A0A0A0",
    "black": "dark charcoal #3C3C3C with light grey highlights",
    "brown": "brown #AA6428",
    "tan": "sand #D2AA6E",
}
# name: (shape with the wall side at the top edge, catalog colour, width, depth in cells)
SPECS = {
    "aquarium": ("a rectangular aquarium tank with water, a few small fish and water plants inside", "blue", 2, 1),
    "arm_chair": ("an upholstered armchair: backrest along the top edge, armrests on the left and right, seat cushion", "brown", 3, 3),
    "ashcan": ("a round kitchen trash can with a closed lid, hinge at the back", "grey", 2, 2),
    "bathroom_sink": ("a bathroom washbasin on a small vanity, tap along the top edge", "white", 3, 2),
    "bathtub": ("a bathtub with a rounded inner basin, taps at the left short end, long side along the top edge", "white", 6, 3),
    "bed": ("a neatly made double bed: a thick headboard bar along the top edge, two rectangular pillows below it, "
            "then a plain flat blanket covering the lower three quarters with a hem along the foot", "purple", 6, 10),
    "bicycle": ("a bicycle lying lengthwise: two wheels, frame and handlebar", "red", 2, 1),
    "bin": ("a wheelie bin with a closed lid and a handle", "purple", 2, 2),
    "boiler": ("a boiler unit: flat top, pipes at the back along the top edge", "white", 2, 2),
    "book_shelf": ("a bookcase: top board, back along the top edge, a row of book spines along the bottom edge", "brown", 3, 2),
    "box": ("a closed cardboard box with tape across the flaps", "tan", 2, 2),
    "bucket": ("a round bucket with a handle", "blue", 2, 2),
    "cabinet": ("a low cabinet: flat top with a rim, back along the top edge, two drawer fronts with handles along the bottom edge", "brown", 3, 2),
    "chair": ("a dining chair: backrest along the top edge, square seat", "brown", 2, 2),
    "chest": ("a storage chest with metal bands and a closed lid", "tan", 3, 2),
    "clothes-dryer": ("a tumble dryer: flat top, control panel strip along the bottom edge", "white", 3, 2),
    "coffee_table": ("a low coffee table with a bare top and rounded corners", "tan", 2, 4),
    "copier": ("a large office photocopier: document feeder on top, control panel along the bottom edge", "grey", 3, 2),
    "countertop": ("a kitchen countertop: bare worktop with a thin backsplash along the top edge", "tan", 3, 2),
    "desk": ("a work desk: bare flat desktop, back edge along the top", "tan", 6, 3),
    "dishwasher": ("a dishwasher: flat top, control panel strip along the bottom edge", "grey", 3, 2),
    "dresser": ("a chest of drawers: flat top, back along the top edge, drawer handles along the bottom edge", "brown", 4, 2),
    "electrical-panel": ("an electrical cabinet: flat top, door edge along the bottom edge", "grey", 2, 1),
    "floor-lamp": ("a floor lamp: a round lampshade over a round base", "black", 1, 1),
    "freezer": ("a chest freezer: closed lid with a handle along the bottom edge", "white", 3, 2),
    "fridge": ("a two-door refrigerator: back along the top edge, door handles on the bottom edge", "white", 4, 3),
    "kids_bed": ("a single kids bed: headboard along the top edge, one pillow, duvet", "purple", 3, 6),
    "lounge_chair": ("a lounge chair: reclined backrest along the top edge, long deep seat, armrests on the left and right", "brown", 3, 3),
    "microwave": ("a microwave oven: flat top, door edge with a handle along the bottom edge", "grey", 2, 1),
    "mirror": ("a free-standing floor mirror: slim frame around a reflective glass panel, small stand feet", "white", 2, 2),
    "nightstand": ("a small nightstand: bare square top with a rim, small drawer handle on the bottom edge", "brown", 2, 2),
    "ottoman": ("an upholstered ottoman pouf with button tufting", "tan", 3, 2),
    "oven": ("a kitchen oven: flat top with a dark glass panel, control knobs along the bottom edge, no burners", "grey", 3, 2),
    "printer": ("an office printer with a paper output tray along the bottom edge", "grey", 2, 2),
    "safe": ("a safe: flat top, door edge with a dial along the bottom edge", "grey", 2, 1),
    "server-rack": ("a server rack cabinet: flat top with ventilation slots", "black", 2, 1),
    "shelf": ("an empty open shelf unit: top board with side panels, back along the top edge", "brown", 3, 2),
    "shop-shelf": ("a long store shelving unit: top shelf board with side uprights", "grey", 6, 2),
    "shower": ("a square shower tray with a centre drain and a glass screen, shower head on the top edge", "white", 4, 4),
    "sideboard": ("a long sideboard: flat top, back along the top edge, door handles along the bottom edge", "brown", 5, 2),
    "side_table": ("a small square side table with a bare top", "tan", 2, 2),
    "sink": ("a kitchen sink: a basin set in a countertop, tap along the top edge", "white", 3, 2),
    "sofa": ("a three-seat sofa: backrest along the top edge, armrests on the left and right, three seat cushions", "red", 8, 3),
    "stove": ("a cooktop with four round burners, control knobs along the bottom edge", "grey", 3, 2),
    "table": ("a bare rectangular dining table", "tan", 5, 8),
    "toaster": ("a two-slot toaster with two bread slots on top", "grey", 2, 1),
    "toilet": ("a toilet: cistern tank along the top edge, oval bowl with seat toward the bottom", "grey", 2, 3),
    "tripod": ("a camera tripod: three splayed legs meeting at a small camera head", "black", 1, 1),
    "tv-stand": ("a low tv stand: bare flat top, cabinet doors along the bottom edge", "tan", 5, 2),
    "vanity": ("a bathroom vanity unit: countertop with an inset round washbasin, tap along the top edge", "brown", 4, 2),
    "vending-machine": ("a vending machine: flat top, glass front edge along the bottom edge", "red", 2, 1),
    "wardrobe": ("a two-door wardrobe: flat top panel, back along the top edge, doors along the bottom edge", "brown", 6, 3),
    "washing-machine": ("a washing machine: flat top, control panel strip along the bottom edge", "white", 3, 2),
    "water-cooler": ("a water cooler: round water bottle on a square body", "blue", 1, 1),
}


def green_keyed(color: str) -> bool:
    """Purple things lie too near magenta to be keyed off it."""
    return color == "purple"


def generate(name: str) -> bytes:
    thing, color, w, d = SPECS[name]
    size = "1024x1024" if 0.8 <= w / d <= 1.25 else ("1536x1024" if w > d else "1024x1536")
    key = "green (#00FF00)" if green_keyed(color) else "magenta (#FF00FF)"
    body = {"model": "gpt-image-2", "size": size, "background": "opaque", "prompt": STYLE.format(thing=thing, color=COLORS[color], w=w, d=d, key=key)}
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"}
    req = urllib.request.Request(IMAGES_URL, json.dumps(body).encode(), headers)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=600) as resp:
                return base64.b64decode(json.load(resp)["data"][0]["b64_json"])
        except (urllib.error.URLError, TimeoutError) as error:
            print(f"retry {name}: {error}", flush=True)
            time.sleep(20 * (attempt + 1))
    raise RuntimeError(f"{name}: no image after retries")


def to_sprite(raw: bytes, green: bool, cells: tuple[int, int]) -> Image.Image:
    """Key out the background, crop to the piece, shrink it to the footprint's pixels and keep only its shades."""
    rgb = np.asarray(Image.open(io.BytesIO(raw)).convert("RGB")).astype(float)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    keyness = g - np.maximum(r, b) if green else np.minimum(r, b) - g
    alpha = np.clip((200 - keyness) / 120, 0, 1)
    im = Image.fromarray(np.dstack([rgb, alpha * 255]).astype(np.uint8), "RGBA")
    im = im.crop(im.getchannel("A").point(lambda v: 255 if v > 128 else 0).getbbox())
    small = np.asarray(im.resize((cells[0] * PIXELS_PER_CELL, cells[1] * PIXELS_PER_CELL), Image.BOX)).astype(float)
    opaque = small[..., 3] >= 128
    light = small[..., :3] @ [0.299, 0.587, 0.114]
    base = max(1.0, float(np.median(light[opaque])))
    shade = np.where(light <= base, light / base * 128, 128 + (light - base) / max(1.0, 255 - base) * 127)
    return Image.fromarray(np.dstack([np.clip(shade, 0, 255), opaque * 255]).astype(np.uint8), "LA")


def job(name: str, raw_dir: Path) -> str:
    thing, color, w, d = SPECS[name]
    raw_path = raw_dir / f"{name}.png"
    if not raw_path.exists():
        try:
            raw_path.write_bytes(generate(name))
        except RuntimeError as error:
            return f"FAILED {error}"
    to_sprite(raw_path.read_bytes(), green_keyed(color), (w, d)).save(SPRITES / f"{name}.png")
    return name


if __name__ == "__main__":
    raw_dir = Path(sys.argv[1])
    raw_dir.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        for name in pool.map(lambda n: job(n, raw_dir), sys.argv[2:] or SPECS):
            print("ok", name, flush=True)
