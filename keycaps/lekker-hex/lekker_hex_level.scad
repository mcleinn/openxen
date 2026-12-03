// lekker_hex_level.scad - second keycap version for a sloped board: levelled top, slanted rim.
//
// The board is mounted sloping (about 25 deg rising to the back, 15 deg with the left edge lower). This keycap
// turns its top back towards level, so the player presses more or less from above. Frame: X east, Y north,
// Z along the switch axis, Z = 0 at the socket ceiling (the surface that sits on the top of the switch stem).
//
//  - Top: a flat plane, tilted against the board by TOP_PITCH / TOP_ROLL; 1 mm shell, hollow below.
//  - Walls: follow the key grid outline and stay parallel to the switch axis, so the gaps to the neighbours
//    are those of the plain keycap (lekker_hex.scad) and a pressed key slides straight down.
//  - Rim: not parallel to the board. It is shallow at the front (south), where the slanted walls face the
//    player and pass the corners of the switch housing, and deep at the back (north), where the switch's
//    light shaft is. The two back shoulders, which also pass housing corners, are cut back (notches); they
//    face the next row and are not seen.
//  - Stem: the tested socket of the plain keycap, taken from lekker_hex_mounted.stl (RIM_EXTRA = 4).
//
// Render:  openscad -o lekker_hex_level.stl lekker_hex_level.scad                    (print orientation)
//          openscad -D PRINT=false -o lekker_hex_level_mounted.stl lekker_hex_level.scad

use <utils.scad>
$hex_grid = [19.2, 19.2];   // key pitch in a row, distance of the rows
$fn = 64;

PRINT = true;               // true: top face on the bed; false: as mounted (Z = switch axis)

TOP_PITCH = 16.25;          // degrees the top is turned back against the board, north-south (south end higher)
TOP_ROLL = -11.25;          // ... east-west; negative: west end higher (board mounted with the left edge lower)
HEAD_MIN = 3;               // top surface above the socket ceiling at the lowest point of the top
TOP_THICKNESS = 1;
WALL = 1.0;

RIM_CENTRE = 3.54;          // rim depth below the socket ceiling at the key centre
RIM_SLOPE_NS = 0.191;       // mm deeper per mm towards the north (0 = rim parallel to the board)
RIM_SLOPE_EW = 0;           // mm deeper per mm towards the east
NOTCH_DEPTH = 2.2;          // rim depth left at the two back shoulders
NOTCH_FROM_X = 4.3;         // the notches cover |x| > this ...
NOTCH_FROM_Y = 5.0;         // ... and y > this (housing corners are near (+-7, 7))

KEY_WIDTH_RIM = 18.2;       // across the vertical edges, as lekker_hex.scad (KEY_UNIT - BETWEENSPACE)
KEY_WIDTH_TOP = 17.2;
TAPER_FROM = -4;            // the walls taper between these heights, straight below and above
TAPER_TO = 3;
CORNER_RADIUS = 1;

STEM_STL = "lekker_hex_mounted.stl";
STEM_STL_CEILING_Z = 4;     // height of the socket ceiling in that STL (its RIM_EXTRA)
STEM_RADIUS = 3.0;

// --- top plane ---
top_n = [-cos(TOP_PITCH) * sin(TOP_ROLL), sin(TOP_PITCH), cos(TOP_PITCH) * cos(TOP_ROLL)];
top_sx = -top_n[0] / top_n[2];   // dz/dx of the top
top_sy = -top_n[1] / top_n[2];   // dz/dy
cell = [[0, 12], [9.6, 7.2], [9.6, -7.2], [0, -12], [-9.6, -7.2], [-9.6, 7.2]] * (KEY_WIDTH_TOP / 19.2);
top_h0 = HEAD_MIN - min([for (v = cell) top_sx * v[0] + top_sy * v[1]]);   // top height at the key axis
function top_z(x, y) = top_h0 + top_sx * x + top_sy * y;
function rim_depth(x, y) = RIM_CENTRE + RIM_SLOPE_EW * x + RIM_SLOPE_NS * y;

echo(str("top: ", HEAD_MIN, " to ", max([for (v = cell) top_z(v[0], v[1])]), " mm above the socket ceiling, ",
         top_h0, " at the axis"));
echo(str("rim depth below the ceiling: south tip ", rim_depth(0, -11.3), ", front housing-corner zones ",
         rim_depth(-7, -7), " / ", rim_depth(7, -7), ", sides ", rim_depth(8.6, 0), ", north tip ", rim_depth(0, 11.3),
         ", back shoulders ", NOTCH_DEPTH));

// everything below the plane z = z0 + sx*x + sy*y
module below(z0, sx, sy) {
    multmatrix([[1, 0, 0, 0], [0, 1, 0, 0], [sx, sy, 1, z0], [0, 0, 0, 1]])
        translate([-50, -50, -100]) cube([100, 100, 100]);
}

module outline(d, inset) { offset(delta=-inset) grid_hex(d, CORNER_RADIUS); }

// the wall prism, endless in Z: straight, tapered between TAPER_FROM and TAPER_TO, straight
module prism(inset) {
    translate([0, 0, -30]) linear_extrude(30 + TAPER_FROM + 0.001) outline(KEY_WIDTH_RIM, inset);
    hull() {
        translate([0, 0, TAPER_FROM]) linear_extrude(0.001) outline(KEY_WIDTH_RIM, inset);
        translate([0, 0, TAPER_TO]) linear_extrude(0.001) outline(KEY_WIDTH_TOP, inset);
    }
    translate([0, 0, TAPER_TO]) linear_extrude(40) outline(KEY_WIDTH_TOP, inset);
}

module shell() {
    difference() {
        intersection() { prism(0); below(top_h0, top_sx, top_sy); }
        intersection() { prism(WALL); below(top_h0 - TOP_THICKNESS, top_sx, top_sy); }
        // slanted rim
        below(-RIM_CENTRE, -RIM_SLOPE_EW, -RIM_SLOPE_NS);
        // back shoulders
        for (s = [-1, 1]) translate([s > 0 ? NOTCH_FROM_X : -NOTCH_FROM_X - 30, NOTCH_FROM_Y, -40])
            cube([30, 30, 40 - NOTCH_DEPTH]);
    }
}

module stem() {
    // tested socket of the plain keycap
    intersection() {
        translate([0, 0, -STEM_STL_CEILING_Z]) import(STEM_STL);
        translate([0, 0, -STEM_STL_CEILING_Z - 0.01]) cylinder(r=STEM_RADIUS, h=STEM_STL_CEILING_Z + 0.01);
    }
    // post from the socket ceiling up to the top
    intersection() {
        translate([0, 0, -0.01]) cylinder(r=STEM_RADIUS, h=40);
        below(top_h0 - TOP_THICKNESS / 2, top_sx, top_sy);
    }
}

module keycap() { shell(); stem(); }

if (PRINT)
    // top face down: undo the tilt of the top, then turn over
    rotate([180, 0, 0]) rotate([TOP_PITCH, 0, 0]) rotate([0, TOP_ROLL, 0]) translate([0, 0, -top_h0]) keycap();
else
    keycap();
