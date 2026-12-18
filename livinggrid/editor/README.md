# editor

Draws a house by hand for a scene: its rooms' floors, the doorways in their walls and the furniture from the catalog. The saved `DrawnHouse` is both a `Layout` and a `Furnisher`, so a `Generator` builds it in place of the procedural pair; doors, stocking and the reachability check run as for a generated house.

```bash
python -m livinggrid.editor simple flat.pkl              # a new empty 40x30 house for the rooms of `simple`
python -m livinggrid.editor simple flat.pkl --seed 0     # a new house that starts from `simple` generated with seed 0
```

```python
from livinggrid import LivingGrid
from livinggrid.editor import DrawnHouse
from livinggrid.generation import Generator

env = LivingGrid("simple")
house = DrawnHouse.load("flat.pkl")
env.generator = Generator(house, house)
state = env.reset(seed=42)
```

**Steps.** Keys `1`–`3` switch between them.
1. **Rooms.** Pick one of the scene's rooms and drag to paint its floor in any shape; the right button erases. A cell beside another room's floor stays wall.
2. **Doors.** A click on a wall cell beside a floor opens a doorway cell; side by side cells make one doorway. `T` swaps a door for an open span. The doorway that borders a single room is the entrance.
3. **Furniture.** Type to filter the catalog, compound names included (`fiction_book_shelf`); `space` turns the piece, a click stands it, the right button removes it. A piece that lets agents by hangs on the wall unless it stands beside a host, as a chair at a table.

`Enter` names the rooms left unpainted, a missing entrance, or the furniture nobody can reach from the front door. `Ctrl+Z` undoes, `Ctrl+S` saves.

Every room of the scene must be painted. The house holds what is drawn: scenarios and routines that need furniture it lacks fail when they are staged.
