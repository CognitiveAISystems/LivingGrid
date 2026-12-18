"""`python -m livinggrid.editor <scene> <house.pkl>`: edit a drawn house for a scene's rooms; a new one starts empty or, with `--seed`, from the generated house."""

import argparse
from pathlib import Path

from livinggrid.household.catalog import load_scene
from livinggrid.living.env import LivingGrid

from .app import run
from .drawn import DrawnHouse

parser = argparse.ArgumentParser(prog="python -m livinggrid.editor")
parser.add_argument("scene", help="the scene whose rooms and catalog the house uses, e.g. simple")
parser.add_argument("path", type=Path, help="the drawn house to open, or to create")
parser.add_argument("--size", default="40x30", help="a new house's grid, columns x rows")
parser.add_argument("--seed", type=int, help="start a new house from the scene generated with this seed")
args = parser.parse_args()

if args.path.exists():
    house = DrawnHouse.load(args.path)
elif args.seed is not None:
    house = DrawnHouse.of(LivingGrid(args.scene).reset(seed=args.seed))
else:
    width, height = map(int, args.size.split("x"))
    house = DrawnHouse(width, height)
run(load_scene(args.scene), house, args.path)
