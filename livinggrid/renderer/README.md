# renderer

Draws a `HouseWorld` with pygame in the MiniGrid style. `Renderer(palette).render(state, tile, view, zones, speech)` returns a Surface at `tile` pixels per cell, cut to `view` (a pixel rect of the whole picture) so a zoomed-in camera draws only what it shows; `fit_tile` picks the largest tile that fits a box.

**Layers.** The static background (room floors, a faint grid, walls, assets, room and asset labels) is cached per tile and redrawn when a door moves. Furniture is drawn in muted colours so agents stay the accent. Over it, in order:
1. the reach zone of each agent in `zones`, shaded;
2. one ball per cell for the items lying in the open there, the items on an asset spread over its footprint, a pile showing its count;
3. the agents, as triangles pointing where they face, with the item they hold at the tip and an arc for a durative action under way; under the name, a tag with the activity the caller passes in `activities` and the action the agent has taken;
4. a speech bubble over each agent in `speech`.

Labels, item counts, speech text and the grid appear only at tiles big enough to read them.

**Assets.** An asset is drawn from a sprite in `sprites/`, a grey shade map tinted to the asset's colour and turned to its facing. A lookup falls back from the full name to the type, then to the last word of the type. Without a sprite, an asset is an outlined box in its colour. Doors and wall-hung assets have their own drawing.

**Sprites.** `make_sprites.py` asks an image model for each piece and converts the picture into a shade map, in which shade 128 stands for the asset's own colour.

**Inspector.** `inspector.py` maps a pixel to a cell and lists what stands and lies there: asset → part → contents, stopping at anything shut.
