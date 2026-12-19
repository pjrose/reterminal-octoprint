# Rev E for the 5-inch reTerminal CM4 and Arducam B0282

All dimensions in mm. Read the adapter from the rear of the display.

Choose the plug fit
-------------------
Measure the mold around the HDMI plug in its narrow direction. Keep the
rear expansion cover installed. Use one version only.

| Version | Plug thickness | Case to seat | Base to seat | Cover gap | Check | Bridge | Complete stand |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Low-E | Up to 12.8 | 11.2 | 8.0 | 0.66 | [3MF](../PrusaSlicer/RevE/Check-Low-E.3mf) | [3MF](../PrusaSlicer/RevE/Bridge-Low-E.3mf) | [3MF](../PrusaSlicer/RevE/Stand-Low-E.3mf) |
| TallPlug-E | Up to 15.0 | 12.4 | 9.2 | 0.76 | [3MF](../PrusaSlicer/RevE/Check-TallPlug-E.3mf) | [3MF](../PrusaSlicer/RevE/Bridge-TallPlug-E.3mf) | [3MF](../PrusaSlicer/RevE/Stand-TallPlug-E.3mf) |

Nominal CAD clearances at the stated thickness, for a centered plug up
  to 24 wide and 42 long. Both models include 10 extra mm of insertion
  travel. If the molding is asymmetric or you are near a limit, print the
  matching Check piece first. Thicker plugs require a fresh fit check.

Rev D used 15.2 mm seats. At an 8 mm total seat height the jack would fit,
but the 12.8 mm plug would extend 1.54 mm into the case. Cutting more of
the printed bridge cannot fix that interference.

Choose the print
----------------
![Bridge with connected support rails and four PCB seats](Bridge-RevE.png)

- **Check** – Optional adapter fit test. Locate it on the upper left and
  center left M4 inserts. Check both slots, screws and plug.
- **Bridge** – One replacement bridge. The previous feet still fit.
- **Stand** – One bridge and two new feet with solid runners.

Each 3MF contains geometry only. Start with PETG, 0.20 mm layers, 5 walls,
5 top and bottom layers and 35% gyroid. Use the supplied print orientations.
Check the four short spans over the M3 screw recesses in the slicer. For STL
use one bridge and two copies of Foot-print-two. Do not print the assembly.

Installation
------------

![Rear view of the Low-E assembly and camera cable orientation](Low-E-back.png)
1. Fit two M3 hex nuts per foot, 5.5 mm across flats. Two M3 x 12 button
   heads per foot enter from the case side. Check that the heads sit below
   the plastic. Keep the long ends of the feet toward the rear.
2. Disconnect power and feed the flex through the window. Fit all six M4
   screws before seating the adapter. The M4 lands are 3.2 mm thick. Use
   low button heads up to 8 mm wide and 2.2 high. Check available thread
   depth and keep 1 mm free before the screws bottom out.
3. Hold the board horizontally with the HDMI jack pointing to the USB-C
   side, right in rear view. The jack and latch face the reTerminal. The
   two slots are aligned. Seat the ribbon at the latch and verify pin 1
   and contact orientation. Check that the plug clears the cover without
   lifting the board or pressing against the jack.
4. Fit four M2.5 x 6 thread-forming screws suitable for plastic. The pilot
   is 2.08 mm diameter and 5.2 mm deep. Tighten by hand until seated.
   Support the cable weight. Use this camera link with the other Arducam
   adapter only.

Geometry
--------
The connected rails support all four holes. Only the final 2 mm of each
seat project above the rails. The center M4 web ties both rails together.
There is an open recess for the jack and a 45-degree relief over the cover.
The low bridge has about 21% more solid CAD volume than Rev D. Actual
filament consumption depends on slicer settings.

The original 63-degree angle, six case mounting points, 58 x 23 board
pattern and nominal slot alignment are unchanged. The B0282 board is
modeled as 65 x 30 x 1.6. Slot offset is estimated at 23.2 from the left
and 11.5 from the bottom. The desktop STEP assemblies use simplified
electronics and a schematic ribbon. Their plug is shown at 12.8 mm in
both versions. The larger clearance was tested with a separate envelope.

Digital checks used the Seeed case geometry and estimated adapter and
plug profiles. Print meshes and interference checks passed. Physical fit,
strength and electrical operation have not been tested.


## CAD and verification

The [Low-E](Low-E-desktop.step.gz) and [TallPlug-E](TallPlug-E-desktop.step.gz) reference assemblies are gzip-compressed STEP files. Decompress before opening in CAD. They include simplified hardware. Use the separate print parts for fabrication.

Run from the repository root in a clean Python 3.12 environment.

    python -m pip install -r stand/Source/requirements.txt
    python stand/RevE/stand.py
    python stand/RevE/plates.py
    python stand/RevE/meshcheck.py

The first two scripts generate the STL, STEP and 3MF files in the local kit directory. The last checks both sets of plates against the generated parts, including bore locations, pilot floors, mesh volume and print-bed placement. The ribbon model in [route.py](route.py) uses nominal slot and connector positions. The reference assemblies, render and original case clearance study are separate from the print build.
