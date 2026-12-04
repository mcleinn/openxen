# Board revision 1: production files as ordered

The files of the first openxen-m56 order at JLCPCB (order 8474630A, November 2026). The boards of this order work.
To build the same modules, upload these files to JLCPCB as described in the main README ("1. Order at JLCPCB"):

| File | Upload as |
| --- | --- |
| `openxen-m56.zip` | the Gerber file |
| `openxen-m56_bom.csv` | BOM |
| `openxen-m56_positions.csv` | CPL (pick-and-place) |

`openxen-m56_bom-JLCPCB-matched.xls` is JLCPCB's matching of that BOM for the order (5 boards, downloaded
2026-11-07). Every line is matched to our own LCSC number. Only the 100n capacitor line is "Unconfirmed", and has
to be confirmed by hand, or its quantity stays 0. Use it to compare when you match the BOM yourself: stock and
prices will have changed.

How these files relate to the order:

- **Gerbers:** made on 2026-11-10 by `hardware/fab/make_fab.py`. Compared with the Gerbers actually uploaded
  (2026-11-07), all layers are identical except the bottom silkscreen. The uploaded one also printed the
  JLCPCB correction fields, which were hidden afterwards. Electrically, these are the ordered boards.
- **BOM:** identical to the order, line by line.
- **CPL:** contains the per-part rotation corrections (`hardware/fab/jlc_corrections.json`). These were made
  before the order was placed. JLCPCB's own data for the order contains no CPL to compare with.
