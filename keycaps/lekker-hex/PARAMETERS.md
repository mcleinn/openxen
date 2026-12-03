# lekker-hex keycaps

Hexagon keycaps for the Wooting Lekker Tikken switches (MX cross stem) of the openxen module. They fit its key
grid: 19.2 mm pitch in a row, rows 19.2 mm apart, every second row shifted by 9.6 mm. This folder holds only the
STL files. The plain keycap was made with Riskable's
[Keycap Playground](https://github.com/riskable/keycap_playground) (OpenSCAD, commit `8c16a84`), using the
settings below. Keycap Playground has no licence, so its files are not copied here.

| File | What |
| --- | --- |
| `lekker_hex.stl` | plain keycap |
| `lekker_hex_level.stl` | keycap for the sloped board |

Both are in print orientation: top face on the bed, stem up, no supports.

## Plain keycap: Keycap Playground settings

Start from `keycap_playground.scad` and change these values. Everything not listed keeps its default.

| Setting | Playground default | lekker-hex | Result |
| --- | --- | --- | --- |
| `KEY_PROFILE` | | `""` | no profile preset |
| `POLYGON_EDGES` | 4 | 6 | hexagon |
| `KEY_UNIT` | 19.05 | 19.2 | the openxen key pitch |
| `BETWEENSPACE` | 0.8 | 1.0 | 1.0 mm gap to all six neighbours (with the grid outline below) |
| `KEY_HEIGHT` | 9 | 7 | 3 mm head + 4 mm rim |
| `KEY_TOP_DIFFERENCE` | 5 | 1 | top 0.5 mm narrower on every side |
| `DISH_DEPTH` | 1 | 0 | flat top |
| `CORNER_RADIUS` | | 1 | |
| `CORNER_RADIUS_CURVE` | 3 | 1 | |
| `STEM_TYPE` | `box_cherry` | `round_cherry` | |
| `STEM_HEIGHT` | | 4 | 4 mm socket |
| `STEM_INSET` | 1 | 0 | the socket's end is level with the rim (`KEY_HEIGHT` - 3 - `STEM_HEIGHT`) |
| `STEM_SIDE_SUPPORTS` | `[0,1,0,0]` | `[0,0,0,0]` | |
| `STEM_SIDES_WALL_THICKNESS` | 0.8 | 0 | wall 1.0 mm (`WALL_THICKNESS` 0.45 × 2.25) |
| `KEY_ROTATION` | `[0,110.1,90]` | `[0,180,0]` print, `[0,0,0]` mounted | top face on the bed |

The rim reaches 4 mm below the head, to catch the light from the switch's light shaft. Tested on a real Lekker
Tikken on 2026-11-25 (0.4 mm nozzle, PLA): the cross fits, and rims of 2, 4, 5 and 6 mm all went on. A 6 mm rim
can get stuck when pressed deeply, so the rim stays at 4 mm.

### The outline: the key grid's cell, not a regular hexagon

A Playground hexagon is regular, with its flat sides facing north and south. The openxen grid needs the cell of
the key grid instead: 18.2 mm east-west and 22.65 mm north-south, with a corner pointing north and the same
1.0 mm gap on all six edges. For this, `rpoly` in the Playground's `utils.scad` was changed:

- **Corner to the north:** a hexagon starts at 90° instead of the 45° upstream uses for every polygon.
- **The grid's cell:** with `$hex_grid = [19.2, 19.2]` (pitch in a row, distance of the rows) set by the entry
  file, a hexagon is drawn as the cell of that grid, moved inwards by the same amount on all six edges. `d` is
  the width across the two vertical edges, so the gap to every neighbour is pitch − `d`. The top and bottom
  outlines are joined with `hull()`:

```openscad
module grid_hex(d, r) {
    px = $hex_grid[0];
    py = $hex_grid[1];
    y_top = (px*px/4 + py*py) / (2*py);     // corner on the Y axis
    y_side = (py*py - px*px/4) / (2*py);    // corners on the vertical edges
    offset(r=r) offset(delta=-((px - d)/2 + r))
        polygon([[0,y_top], [px/2,y_side], [px/2,-y_side], [0,-y_top], [-px/2,-y_side], [-px/2,y_side]]);
}
```

## Keycap for the sloped board

The board is mounted sloping: about 25° rising to the back, and 15° with the left edge lower. This keycap turns
its top back towards level, so the player presses more or less from above. It is a separate OpenSCAD model, not
a Playground setting. It uses the outline above, and as its stem the tested socket of the plain keycap.

| Value | Setting |
| --- | --- |
| Top | flat, 1 mm shell, tilted against the board by 16.25° north-south (south end higher) and 11.25° east-west (west end higher); its lowest point 3 mm above the socket ceiling |
| Walls | 1.0 mm, the grid outline (18.2 mm across the vertical edges at the rim, 17.2 at the top, tapering between 4 mm below and 3 mm above the socket ceiling), parallel to the switch axis, so the gaps are those of the plain keycap and a pressed key slides straight down |
| Rim | 3.54 mm below the socket ceiling at the key centre, 0.191 mm deeper per mm towards the north: shallow at the front, where the walls pass the corners of the switch housing, deep at the back, where the light shaft is |
| Notches | the two back shoulders (\|x\| > 4.3 mm, y > 5.0 mm) cut back to 2.2 mm rim depth, clear of the housing corners near (±7, 7) |
| Corners | radius 1 mm |

## Printing

Recommended filament: translucent PLA (for example colorFabb PLA/PHA Milky White) or translucent PETG, so the
key's LED shines through the keycap.

### Settings that worked

These are taken from the sliced plates we printed, on a Bambu Lab A1 mini in Bambu Studio. They are the
"0.12mm Fine @BBL A1M" process with the changes below, and the generic PLA or PETG filament profile.

**Both filaments:**

| Setting | Value |
| --- | --- |
| Printer, nozzle | Bambu Lab A1 mini, 0.4 mm |
| Plate | Textured PEI |
| Layer height | 0.12 mm (first layer 0.2 mm) |
| Walls, top and bottom shells | 2 walls; 5 top and 5 bottom layers |
| Infill | 15 %, **octagram spiral** for sparse and internal solid infill (the spiral shows through translucent filament) |
| Brim | outer only, 4 mm wide, 0.2 mm gap to the part |
| Supports | none (printed top face down, stem up) |
| Orientation | as in the STL files |

**PLA and PETG:**

| Setting | PLA | PETG |
| --- | --- | --- |
| Filament profile | Generic PLA @BBL A1M | Generic PETG @BBL A1M |
| Nozzle temperature | 220 °C | **255 °C** |
| Plate temperature | 60 °C | 70 °C |
| Part cooling fan | 60–80 % | **10–30 %**, overhangs 40 % |
| Outer / inner wall speed | 200 / 350 mm/s | **60 / 100 mm/s** |
| Max. volumetric speed | 12 mm³/s | 8 mm³/s |
| Flow ratio | 0.98 | 1.0 |
| Min. layer time | profile default | 15 s |

The bold PETG values replaced a first test at 245 °C with 40–90 % fan, fast walls and flow 0.95. The plate of 36
sloped-board keycaps was printed with the values above.

**What a plate takes:**

| Plate | Time | Filament |
| --- | --- | --- |
| 10 plain keycaps, PLA | 50 min | 10 g |
| 36 sloped-board keycaps, PLA | 3 h 27 min | 44 g |
| 36 sloped-board keycaps, PETG | 4 h 28 min | 46 g |

Up to 42 plain keycaps fit on one plate, with about 10 mm margin to the edge of the bed.
