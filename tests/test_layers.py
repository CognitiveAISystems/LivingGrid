"""The layers stand one on another; a module imports from its own layer and the layers below only."""

import ast
from pathlib import Path

PACKAGE = Path(__file__).parents[1] / "livinggrid"
# Bottom first; the root modules of the package stand on top. The core libraries come first.
LAYERS = ("core/space", "core/world", "household", "generation", "scenarios")


def layer_of(path: Path) -> int:
    """How high a module or package of `livinggrid` stands."""
    parts = path.relative_to(PACKAGE).parts
    name = "/".join(parts[:2]) if parts[:1] == ("core",) else parts[0] if parts else ""
    return LAYERS.index(name) if name in LAYERS else len(LAYERS)


def imported(path: Path) -> list[Path]:
    """Where each `livinggrid` import of a module points, as a path inside the package."""
    targets = []
    for node in ast.walk(ast.parse(path.read_text())):
        if not isinstance(node, ast.ImportFrom):
            continue
        parts = (node.module or "").split(".") if node.module else []
        if node.level:
            targets.append(path.parents[node.level - 1].joinpath(*parts))
        elif parts[0] == "livinggrid":
            targets.append(PACKAGE.joinpath(*parts[1:]))
    return targets


def test_a_layer_imports_from_the_layers_below_only():
    for path in PACKAGE.rglob("*.py"):
        for target in imported(path):
            assert layer_of(target) <= layer_of(path), f"{path} imports {target}"


def test_the_world_knows_space_by_its_interface_only():
    for path in (PACKAGE / "core/world").rglob("*.py"):
        for target in imported(path):
            assert layer_of(target) > 0 or target == PACKAGE / "core/space/base", f"{path} imports {target}"


def test_the_general_layers_name_nothing_of_the_house():
    """The core libraries stay reusable: no agents, rooms, furniture or items in them."""
    words = ("agent", "room", "furniture", "item", "asset", "surface", "wall")
    for path in (PACKAGE / "core").rglob("*.py"):
        source = path.read_text().lower().replace(".items()", "")
        assert not [word for word in words if word in source], path


def test_the_predicative_world_knows_no_kinds_of_entity():
    """Entities are told apart by name and predicates: the predicative world never inspects their classes."""
    for path in (PACKAGE / "core/world").rglob("*.py"):
        source = path.read_text()
        assert "__mro__" not in source and "isinstance(entity" not in source, path


def test_only_space_scene_building_and_drawing_know_cells():
    """Space, scene generation, the renderer and the editor work on cells; everything else sees poses and locations."""
    allowed = (PACKAGE / "core/space", PACKAGE / "household/model/space", PACKAGE / "generation", PACKAGE / "renderer", PACKAGE / "editor")
    for path in PACKAGE.rglob("*.py"):
        if any(path == place or place in path.parents for place in allowed):
            continue
        imports = [node for node in ast.walk(ast.parse(path.read_text())) if isinstance(node, ast.ImportFrom)]
        names = {alias.name for node in imports for alias in node.names}
        assert not names & {"Grid", "Cell", "STEPS"}, path
