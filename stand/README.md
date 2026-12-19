# Desktop stand and Arducam B0282 mount

## Rev E

Start with the [Rev E fit table and six print plates](RevE/README.md). These use connected supports, lower seats and two plug clearances. The previous feet still fit. Use the older designs below only when their geometry fits your cable and board.

## Rev D

Use **Aligned39** for the original 5-inch CM4 reTerminal when the camera cable should exit on the USB-C side. The 63° desk angle and feet are unchanged. Viewed from the rear, the jack points right, the bare board faces you and both connectors face the case.

![Rear view of the Aligned39 bridge, board and cable](Aligned39.png)

### Check fit first

Print [Check-Aligned39.3mf](PrusaSlicer/Check-Aligned39.3mf). Locate it on the upper-left and middle-left M4 inserts. Check all four posts, the latch and the plug housing. Confirm your ribbon reaches the latch with slack. Rev C cable lengths do not apply to this board orientation.

| Dimension | Nominal value |
| --- | --- |
| PCB and hole spacing | 65 × 30 mm PCB, 58 × 23 mm hole pattern |
| Seat height above rear shell | 15.2 mm |
| Slot center on PCB | 23.2 mm from the left, 11.5 mm from the bottom (estimated) |
| Common slot center on case | 62.95 mm left of center, at mid-height |
| Overhang on GPIO side | 16.45 mm |
| Clearance to bridge in CAD | 0.9 mm at the jack, 1.2 mm with a 24 × 15 × 42 mm plug body |

The board and plug models are approximations. Physical fit, cable bends and electrical operation remain unverified.

### Print and assemble Aligned39

1. Choose [the full plate](PrusaSlicer/Stand-Aligned39.3mf) or [the bridge alone](PrusaSlicer/Bridge-Aligned39.3mf) if you have Rev B or C feet. Use the supplied orientation at 100% scale. The 3MF files contain geometry only. For PETG and a 0.4 mm nozzle, start with 0.20 mm layers, five perimeters, five top and bottom layers and 35% gyroid. Inspect the four counterbore bridges in the slicer.
2. Disconnect all power, including USB. Follow [Seeed's camera instructions](https://lab.seeed.co.jp/entry/2024/12/03/120000) for the 15-pin CSI0 connection. Refit the case and heatsink without trapping the flex or antenna wire.
3. Fit two M3 nuts (5.5 mm across flats) in each foot. Install four M3 × 12 mm button heads from the case side. Check that the heads are recessed and the longer ends of the feet face back.
4. Feed the flex through the bridge opening. Install all six low-profile M4 button heads before the PCB. Allow for 3.2 mm of plastic. Measure insert depth and leave 1 mm before bottoming. Maximum head diameter is 8 mm and height is 2.2 mm.
5. Connect the ribbon to the inward-facing latch with the jack pointing right. Verify pin 1 and contacts at both ends. The aligned PCB slot stays open. Seat the board with four M2.5 × 6 mm thread-forming screws for plastic in the 2.08 mm pilots. Tighten gently by hand and support the cable.

**This link carries CSI. Connect only the two matching adapters. Never connect it to HDMI video equipment.**

## Rev C

The stand holds the original 5-inch CM4 reTerminal at 63° with a 102 × 100 mm foot span. Measure the full length of the 15-pin ribbon, including both ends. Dry-fit the matching **Check** part before committing to the full print. Both layouts have been modeled and checked digitally. Physical clearances and the actual cable bend still need verification.

| Ribbon | Partial print | Full plate | Modeled route | Spare |
| --- | --- | --- | ---: | ---: |
| 60 mm | Check-Direct60.3mf | Stand-Direct60.3mf | 58.6 mm | 1.4 mm |
| 50.8 mm | Check-Direct51.3mf | Stand-Direct51.3mf | 50.3 mm | 0.5 mm |

### Route the Rev C ribbon

![Side sections showing the orange ribbon and the two adapter board positions](routing.svg)

The orange line shows the modeled ribbon centerline from CSI0 to the adapter latch. The green board faces the rear of the case. Keep the stiffened ends straight and confirm the actual cable's bend limit before assembly.

### Print and assemble Rev C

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
python stand/Source/aligned39.py
python stand/Source/plates.py
```

The scripts write individual STEP and STL parts and seven 3MF layouts to `stand/Source/kit/`. They check single solids, watertight meshes and placement on a 250 × 210 mm bed. To adjust Rev D for a measured adapter, check `SLOT` in [aligned39.py](Source/aligned39.py) and verify all clearances again.

[Seeed CAD resources](https://wiki.seeedstudio.com/reTerminal/#resources) · [Mounting points](https://wiki.seeedstudio.com/reTerminal_Mount_Options/) · [Adapter kit](https://thepihut.com/products/csi-to-hdmi-adapter-board-raspberry-pi-hq-camera) · [Stand reference](https://www.thingiverse.com/thing:5036319)
