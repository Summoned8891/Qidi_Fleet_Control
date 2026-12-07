# OrcaSlicer & QIDI Box Setup Guide (With or Without Spoolman)

> **Warning — Tested on QIDI Q2 Only:**
> These Klipper macros and OrcaSlicer G-code snippets have been tested **only on QIDI Q2 printers with QIDI Box**.
> Always back up your printer's `config/` folder from Fluidd before editing `printer.cfg`, and monitor the first tool change and print start closely.

---

## Do You Need Spoolman to Monitor QIDI Box Slots?

**No.** QIDI Fleet Control monitors your QIDI Box natively through Klipper's `box_extras` and `save_variables` objects — **Spoolman is completely optional**.

| Feature in QIDI Fleet Control | Without Spoolman (OrcaSlicer + QIDI Box only) | With Spoolman Enabled |
| --- | :---: | :---: |
| Live active/loaded slot (`A1`–`A4` + PTFE route) | Yes | Yes |
| Physical slot presence (`Inserted` vs `Empty`) | Yes | Yes |
| Box temperature, humidity (`% RH`), and heater presets | Yes | Yes |
| Slot filament color & material type | Yes *(via RFID, printer screen, or `SYNC_ORCA_SLOT`)* | Yes *(synced automatically from Spoolman)* |
| Reprint **Filament Pre-Flight Check** | Yes *(checks presence & material type)* | Yes *(checks presence & material type)* |
| Remaining spool weight (`g`) & custom spool names | No *(QIDI Box has no load cells)* | Yes *(tracked automatically by Moonraker)* |
| Click-to-assign spool picker modal in dashboard | No | Yes *(updates `spoolman_slot*`, color, and `orca_id`)* |

---

## Why OrcaSlicer Needs `SYNC_ORCA_BOX`

When you print from **QIDI Studio**, the slicer maps tool numbers (`T0`–`T3`) to QIDI Box slots by writing `value_t0`..`value_t3` into Klipper's `saved_variables.cfg`.

When you print directly from **OrcaSlicer**, Orca sends `T0`–`T3` expecting a clean **1:1 mapping** (`T0 -> slot0`, `T1 -> slot1`, `T2 -> slot2`, `T3 -> slot3`). If a previous print left a custom mapping in `saved_variables.cfg` (or disabled `enable_box`), OrcaSlicer can load the wrong slot or skip QIDI Box switching altogether.

Calling `SYNC_ORCA_BOX AUTO_RELOAD=1` at the top of your OrcaSlicer **Machine start G-code** guarantees:
1. `enable_box = 1`
2. `auto_reload_detect = 1` (automatic filament runout refill to a matching slot, or `0` to disable)
3. Clean 1:1 tool-to-slot mapping (`T0 -> slot0`, `T1 -> slot1`, `T2 -> slot2`, `T3 -> slot3`)

---

## Step 1: Add `orca_box_sync.cfg` to Your QIDI Q2

1. Open **Fluidd** on your printer (`http://<PRINTER_IP>:10088`) and go to **Configuration**.
2. Upload [`examples/orca_box_sync.cfg`](../examples/orca_box_sync.cfg) into the printer's `config/` folder (or create a new file named `orca_box_sync.cfg` and paste its contents).
3. Open `printer.cfg` and add this line near the top alongside the other `[include ...]` directives:

```ini
[include orca_box_sync.cfg]
```

4. Click **Save & Restart** in Fluidd so Klipper loads the `SYNC_ORCA_BOX` and `SYNC_ORCA_SLOT` macros.

---

## Step 2: Configure Machine Start G-code in OrcaSlicer

1. Open **OrcaSlicer** and click the edit icon next to your **Qidi Q2 0.4 nozzle** printer profile.
2. Go to the **Machine G-code** tab → **Machine start G-code**.
3. Make sure `SYNC_ORCA_BOX AUTO_RELOAD=1` is placed **before** `PRINT_START`, and `T[initial_tool]` is called after `PRINT_START` (before the prime line):

```gcode
SYNC_ORCA_BOX AUTO_RELOAD=1
PRINT_START BED=[bed_temperature_initial_layer_single] HOTEND=[nozzle_temperature_initial_layer] CHAMBER=[chamber_temperature] EXTRUDER=[initial_no_support_extruder]
SET_PRINT_STATS_INFO TOTAL_LAYER=[total_layer_count]
M83
T[initial_tool]
M140 S[bed_temperature_initial_layer_single]
M104 S[nozzle_temperature_initial_layer]
M141 S[chamber_temperature]
G4 P3000
G1 X108 Y1 F30000
G0 Z[initial_layer_print_height] F600
G0 X128 E8 F{outer_wall_volumetric_speed/(24/20) * 60}
G0 X133 E.3742 F{outer_wall_volumetric_speed/(0.3*0.5)/4 * 60}
G0 X138 E.3742 F{outer_wall_volumetric_speed/(0.3*0.5) * 60}
G0 X143 E.3742 F{outer_wall_volumetric_speed/(0.3*0.5)/4 * 60}
G0 X148 E.3742 F{outer_wall_volumetric_speed/(0.3*0.5) * 60}
G0 X153 E.3742 F{outer_wall_volumetric_speed/(0.3*0.5)/4 * 60}
G1 X154 Z-0.1
G1 X158
G1 Z1 F600
G1 X108 Y2.5 F30000
G0 Z[initial_layer_print_height] F600
G0 X128 E10 F{outer_wall_volumetric_speed/(24/20) * 60}
G0 X133 E.3742 F{outer_wall_volumetric_speed/(0.3*0.5)/4 * 60}
G0 X138 E.3742 F{outer_wall_volumetric_speed/(0.3*0.5) * 60}
G0 X143 E.3742 F{outer_wall_volumetric_speed/(0.3*0.5)/4 * 60}
G0 X148 E.3742 F{outer_wall_volumetric_speed/(0.3*0.5) * 60}
G0 X153 E.3742 F{outer_wall_volumetric_speed/(0.3*0.5)/4 * 60}
G1 X154 Z-0.1
G1 X158
G1 Z1 F600
```

4. Save your printer profile in OrcaSlicer (e.g., `Qidi Q2 0.4 nozzle - Box Sync`).

> **How multi-color tool changes work:**
> During a multi-material print, OrcaSlicer emits standard `T0`, `T1`, `T2`, `T3` commands. QIDI Q2's built-in `T0`–`T3` macros call `T_MANAGER`, which cuts, retracts, loads the next slot via QIDI Box, and updates `box_extras.loaded_slot`. QIDI Fleet Control picks up that live change automatically.

---

## Step 3: Setting Slot Colors & Materials Without Spoolman (Optional)

If you use non-RFID spools and do **not** run Spoolman, you have two ways to keep slot colors and materials accurate in QIDI Fleet Control (and on the printer screen):

1. **Printer Touchscreen:** Tap the slot in the QIDI Box menu on the printer screen and choose material & color.
2. **Klipper Console / Macro (`SYNC_ORCA_SLOT`):** Run `SYNC_ORCA_SLOT` in Fluidd's console (slots are 0-indexed: `0` = A1, `1` = A2, `2` = A3, `3` = A4):

```gcode
SYNC_ORCA_SLOT SLOT=0 COLOR=#5A6D3D TYPE=PETG
SYNC_ORCA_SLOT SLOT=1 COLOR=#40AA98 TYPE=PETG
SYNC_ORCA_SLOT SLOT=2 COLOR=#151616 TYPE=PLA
```

Supported generic material types mapped by `SYNC_ORCA_SLOT`: `PETG` (`QFG90`), `PLA` (`QFL99`), `ASA` (`QFB98`), `ABS` (`QFB99`), `TPU` (`QFU99`), `PA` (`QFN99`), `PC` (`QFC99`).

---

## Step 4: Using OrcaSlicer Together With Spoolman (Optional)

If you **do** enable Spoolman in QIDI Fleet Control:
- Clicking a slot (`A1`–`A4`) in the dashboard assigns a Spoolman spool to `spoolman_slot0..3` and writes its exact HEX color (`color_slot*`) and material ID (`filament_slot*`, using the optional Spoolman extra field `orca_id` if present).
- Whenever QIDI Box switches the active slot (`T0`–`T3` during a print), QIDI Fleet Control detects the new `box_extras.loaded_slot` and automatically tells Moonraker (`POST /server/spoolman/spool_id`) which spool is active, so filament usage is deducted from the correct spool.
- Keep `SYNC_ORCA_BOX AUTO_RELOAD=1` in OrcaSlicer — it does **not** overwrite `spoolman_slot*`, `color_slot*`, or `filament_slot*`.
