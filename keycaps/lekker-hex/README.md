# lekker-hex

Flat-topped hexagon keycap with a deep rim for the Wooting Lekker Tikken switches (MX cross stem) of the openxen module, on its key grid (19.2 mm pitch in a row, rows 19.2 mm apart, every second row shifted by 9.6 mm).

- `lekker_hex.scad` is the entry file; its defaults are the keycap (no Customizer set needed). It started from the set `Mein Hexagon` in `C:\Dev-Free\keycap_playground`.
- The other `.scad` files are Riskable's Keycap Playground (https://github.com/riskable/keycap_playground) at commit `8c16a84`, unchanged except `rpoly` in `utils.scad`: a hexagon gets a corner on the +Y axis (north on the keyboard), and with `$hex_grid` set by the entry file it takes the shape of the key grid's cell with the same gap on all six edges. The stem and the cross are upstream's, without scaling or rotation.
- `lekker_hex.stl` is the keycap in print orientation (top face on the bed, stem up, no supports).

| Value | Setting | Result |
| --- | --- | --- |
| Outline | `$hex_grid` [19.2, 19.2] | not a regular hexagon but the cell of the key grid: 18.2 mm east-west, 22.65 mm north-south |
| Gap | `KEY_UNIT` 19.2, `BETWEENSPACE` 1.0 | 1.0 mm to all six neighbours |
| Head | `HEAD_HEIGHT` 3, `DISH_DEPTH` 0, `KEY_TOP_DIFFERENCE` 1 | flat top, 3 mm above the top of the switch stem, top 0.5 mm narrower on every side |
| Rim | `RIM_EXTRA` 4, `STEM_SIDES_WALL_THICKNESS` 0 | rim reaches 4 mm below the head (keycap 7 mm high), wall 1.0 mm, to catch the light from the switch's light shaft |
| Stem | `STEM_TYPE` round_cherry, `STEM_HEIGHT` 4, `STEM_INSET` `RIM_EXTRA` - 4 = 0 | 4 mm socket; its end is level with the rim |

Render and check:

```sh
"C:\Program Files\OpenSCAD (Nightly)\openscad.com" --backend=manifold --export-format binstl -o lekker_hex.stl lekker_hex.scad
"C:\Program Files\OpenSCAD (Nightly)\openscad.com" --backend=manifold --export-format binstl -D "KEY_ROTATION=[0,0,0]" -o lekker_hex_mounted.stl lekker_hex.scad
python check_layout.py lekker_hex_mounted.stl ..\..\layout\module.json
```

`check_layout.py` puts the widest outline of the keycap on all 56 key positions and prints the smallest gap; exit code 1 means two keycaps touch.

Tested on a real Lekker Tikken on 2026-11-25 (0.4 mm nozzle, PLA): the cross fits, and test keys with `RIM_EXTRA` 2, 4, 5 and 6 all went on. 6 was printed as a plate of 42 first, but in use those keys can get stuck when pressed deeply, so the rim was set back to 4. Other depths were deleted on purpose so that only one version exists; `RIM_EXTRA` is the only value to change for another depth.

`section_check.py <mounted stl> <png>` draws the keycap on a schematic switch along the slanted hexagon edge, at rest and fully pressed (`lekker_hex_section.png`). Its housing dimensions are guesses from a photo (11.8 mm wide at the top, 14 mm at the plate, sharp corners), not measurements. They do reproduce the test result: the tight spot is where the four corners of the square housing meet the slanted hexagon walls, and fully pressed the estimated clearance there is 0.3 mm for a 4 mm rim, 0.1 mm for 5 mm and -0.1 mm (wedged) for 6 mm, while at rest even the 6 mm rim has 0.8 mm. The straight east and west walls keep more than 1.1 mm and the north and south corners are far from the housing. Above the plate a 6 mm rim ends about 0.2 mm, a 4 mm rim 2.2 mm.

## Module assembly (visual check)

`make_assembly.py` writes `module_assembly.scad`: the keycap on all 56 key positions of one module (from `layout/module.json`), the board outline below, and the plate taken directly from the freexen CNC drawing `C:\Dev-Free\freexen\xenCase\module_top.dxf` (outline, switch cutouts, holes) as an independent reference. `lekker_hex_mounted.stl` is the keycap in mounted orientation, used by the assembly. Heights of the switches are standard MX values, drawn schematically.

```sh
python make_assembly.py
"C:\Program Files\OpenSCAD (Nightly)\openscad.com" --backend=manifold --export-format binstl -o module_assembly.stl module_assembly.scad
```

In `module_assembly.scad`: `KEYCAP_CEILING_Z` must equal the keycap's `RIM_EXTRA`, `PRESSED` shows the keys pressed by that many mm, `KEYCAP_ALPHA` below 1 makes the keycaps see-through in preview mode (as in `module_assembly_top.png`, made with an earlier rim depth; the outline is the same).

## Printing

`lekker_hex_04_x10.gcode.3mf` is a sliced plate of 10 keycaps for the Bambu Lab A1 mini with 0.4 mm nozzle (0.12 mm layers, 50 min, 10 g PLA, Textured PEI plate). Up to 42 fit on one plate with about 10 mm margin to the bed edge (`--copies 42`). Settings as for the earlier Wooting keycaps: octagram spiral for sparse and internal solid infill (visible in translucent PLA), outer brim 4 mm with 0.2 mm gap, bed 60 °C. Sliced with the `3dprint` skill:

```sh
python %USERPROFILE%\.claude\skills\3dprint\scripts\slice.py lekker_hex.stl -o lekker_hex_04_x10.gcode.3mf --nozzle 0.4 --copies 10 --set brim_type=outer_only --set brim_width=4 --set brim_object_gap=0.2 --set sparse_infill_pattern=octagramspiral --set internal_solid_infill_pattern=octagramspiral --fset textured_plate_temp=60 --fset textured_plate_temp_initial_layer=60
```
