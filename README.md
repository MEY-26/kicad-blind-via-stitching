# Blind Via Stitching for KiCad

[Türkçe](README.tr.md)

Stitch one net with vias between **any pair of copper layers**: through,
blind, buried or micro vias, with grid, hexagonal or perimeter-fence patterns
and a live preview. KiCad 10 IPC plugin, English and Turkish interface.

## Why

KiCad's common via-stitching plugins only place through vias across the whole
board stack. On HDI and multilayer boards you often need to tie, for example,
the `GND` pour on `F.Cu` to the `In1.Cu` reference plane only, without
drilling through the inner signal layers.

## Features

- **Layer span**: choose the start and end copper layer. The via type follows
  automatically (through, blind or buried); tick *Microvia* for micro vias.
- **Via properties** as in KiCad's via dialog: front/back tenting, covering and
  plugging, capping, filling (each *From board stackup*, *Yes* or *No*) and
  annular rings. KiCad's stored values are checked after placing; any mismatch
  rolls the change back.
- **Patterns**: square grid, staggered rows, hexagonal, perimeter fence (1–10
  rows) and perimeter fence + inner grid. X and Y spacing are independent; the
  grid is anchored to the board grid origin, so repeated runs line up.
- **Area**:
  - *Net copper overlap* — where the net's filled copper exists on the start and
    end layers (or on every layer of the span);
  - *Selected shapes / zones* — rectangles, circles, polygons, closed line loops
    or zones you select on the PCB, on any layer including User layers;
  - *Whole board outline* — the Edge.Cuts outline, cut-outs excluded.
- **Clearances**, checked only on the layers the via actually passes through:
  copper clearance to other-net tracks, arcs, pads, vias and copper graphics;
  hole-to-hole clearance to existing drills whose span overlaps; board-edge
  clearance; via keepout rule areas. Optionally avoid same-net pads and
  other-net zone copper.
- **Preview** of the area, the allowed region and every via before anything
  changes. *Place vias* re-reads the board and refuses if it changed.
- Vias are grouped as `Via Stitching <net> <start>-<end>`. A later run with
  the same net and span can replace them. If KiCad creates the group in a
  separate transaction, use Ctrl+Z twice to undo the group and the vias.
- **Existing vias** tab: find vias already on the board, including hand-placed
  ones, by net (or any), exact layer span (or any), type, and location (whole
  board, inside a captured area, or only vias selected on the PCB). Matches are
  drawn in the preview; *Select on PCB* selects them in KiCad and *Delete*
  removes them in one undo step. *Apply changes* sets diameter, drill and any
  of the via properties above on all found vias; every field starts at *Keep*,
  so only what you change is written, and KiCad's stored values are verified.
  Locked vias are skipped unless included.
- *Netclass sizes* loads via diameter, drill and clearance from the net class.

## Use

1. Fill the zones (**B**) or tick *Refill zones before calculating*.
2. Start **Blind Via Stitching** from the PCB editor toolbar.
3. Choose the net, start and end layers, via size, pattern and area. For
   *Selected shapes / zones*, select them on the PCB and press *Use PCB
   selection* (the window stays on top).
4. Press **Preview**, check the drawing and count, then **Place vias**.
5. Run DRC. Zones are refilled after placing unless you untick that option.

The KiCad API server must be enabled (Preferences → Plugins).

## Notes and limits

- Windows / KiCad 10.0 testing release. Linux/macOS are untested.
- Footprint copper graphics (logos, copper text inside footprints) are not
  treated as obstacles; DRC will report any conflict.
- Through-hole pads are treated as drilled through every layer.
- Make sure your fabricator supports the chosen via type and span.

## Development

```
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -p "test_*.py"
python build_pcm.py
```

`plugins/core.py` holds the geometry and needs only shapely. `adapter.py`
talks to KiCad through `kicad-python`, `gui.py` is the wxPython window.

MIT licence.
