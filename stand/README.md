# Rev C desktop stand and Arducam B0282 mount

The stand holds the original 5-inch CM4 reTerminal at 63° with a 102 × 100 mm foot span. Measure the full length of the 15-pin ribbon, including both ends. Dry-fit the matching **Check** part before committing to the full print. Both layouts have been modeled and checked digitally. Physical clearances and the actual cable bend still need verification.

| Ribbon | Partial print | Full plate | Modeled route | Spare |
| --- | --- | --- | ---: | ---: |
| 60 mm | Check-Direct60.3mf | Stand-Direct60.3mf | 58.6 mm | 1.4 mm |
| 50.8 mm | Check-Direct51.3mf | Stand-Direct51.3mf | 50.3 mm | 0.5 mm |

## Route the ribbon

![Side sections showing the orange ribbon and the two adapter board positions](routing.svg)

The orange line shows the modeled ribbon centerline from CSI0 to the adapter latch. The green board faces the rear of the case. Keep the stiffened ends straight and confirm the actual cable's bend limit before assembly.

## Print and assemble

1. Check the adapter's 58 × 23 mm hole pattern, plug clearance and flex slack with the partial print indexed to the upper-left corner and left center insert. The model assumes a 1.6 mm PCB, a 16 × 0.20 mm ribbon, a plug body up to 24 × 15 × 42 mm and 4 mm of insertion at the adapter.
2. Slice one Stand plate at 100% scale. Set **PETG, 0.20 mm layers, five perimeters, 35% gyroid**. Each 3MF contains geometry only. For STL, print one matching bridge and two identical feet on their large undrilled sides.
3. Shut down and disconnect all power, including USB. Remove the four rubber feet, rear screws and back cover. Remove the two heatsink screws and heatsink, then the four inner-frame screws. Support the frame to keep the antenna lead slack. [Seeed teardown video](https://www.youtube.com/watch?v=hAfdb603emw) · [CSI connector photo](https://cdn-ak.f.st-hatena.com/images/fotolife/m/matsujirushix/20241202/20241202140002.png)
4. Use the **15-pin CSI0** connector. Route the ribbon through both covers as in [Seeed's camera installation](https://lab.seeed.co.jp/entry/2024/12/03/120000). Refit the heatsink and case without trapping the flex or antenna lead.
5. Insert two M3 hex nuts per foot (5.5 mm across flats). Attach each foot with two M3 × 12 mm button heads from the case side. The long ends face back. Check that all four heads sit below the plastic.
6. Feed the ribbon through the open fork. Install all six M4 button heads (up to 8 mm diameter, 2.2 mm high) before seating the PCB. Allow 3.2 mm for the bridge except at the Direct51 recessed left center screw (1.99 mm). Choose lengths that leave 1 mm before bottoming out.
7. Hold the Pi-side adapter with its socket facing the case and the jack on the left when viewed from behind. **Leave the adapter PCB slot empty.** Run the ribbon straight from the case slit into the latch with one gentle bend. Verify the contacts at both ends. Stop if the stiffener bends, the latch moves or the ribbon pulls taut.
8. Secure the adapter by hand with four M2.5 plastic thread-forming screws (6 mm long for Direct60, 5 mm for Direct51). Support the cable without loading the jack. Check that no solder tails touch metal and the GPIO header is clear.

**Use the HDMI-shaped link only between the paired CSI camera adapters. Never connect it to HDMI video equipment.**

## Rebuild the parts

From the repository root in a Python 3.12 virtual environment, run

```sh
python -m pip install -r stand/Source/requirements.txt
python stand/Source/stand.py
python stand/Source/plates.py
```

The scripts write individual STEP and STL parts and the four 3MF layouts to `stand/Source/kit/`. They check single solids, watertight meshes and placement on a 250 × 210 mm bed.

[Seeed CAD resources](https://wiki.seeedstudio.com/reTerminal/#resources) · [Mounting points](https://wiki.seeedstudio.com/reTerminal_Mount_Options/) · [Adapter kit](https://thepihut.com/products/csi-to-hdmi-adapter-board-raspberry-pi-hq-camera) · [Stand reference](https://www.thingiverse.com/thing:5036319)
