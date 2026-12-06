# Recent Prints Catalog & Reprint — How It Works & Safety Notes

> [!CAUTION]
> **Hardware Testing Disclaimer:**
> The **Reprint** feature has been tested **only on QIDI Q2** printers (with and without QIDI Box).
> Behavior on other Klipper/Moonraker printers, custom toolchangers, or non-QIDI MMU/AMS systems is **not verified**.
> **Always** make sure the build plate is completely clear, verify the loaded filament(s), and **actively monitor the start of the print (first layers)** whenever using Reprint. Use at your own risk.

---

## 1. Where Print History & Thumbnails Come From

QIDI Fleet Control uses **native Moonraker APIs** — no extra plugins or printer-side scripts are required:

1. **History:** `GET /server/history/list` on each configured printer retrieves recent jobs, timestamps, print durations, statuses (`completed`, `cancelled`, `error`), slicer metadata, and the native `exists` flag (whether the `.gcode` / `.gcode.3mf` file still exists on the printer's storage).
2. **Deduplication:** Repeated runs of the exact same filename on the same printer are grouped into one catalog row showing the most recent run date, duration, status, and a repeat counter (`×N`).
3. **Thumbnails:** The backend reads `metadata.thumbnails` from Moonraker and proxies the image through `/api/printer/{id}/gcode-thumb` with a 1-hour browser cache (`Cache-Control: public, max-age=3600`) so browsing your history does not overload the printer's CPU or RAM.

---

## 2. Tags, Favorites & Local Storage

- Available tags: `PROD`, `TEST`, `CAL`, `WORK`, `FUN` (each color-coded).
- Tags and Favorites (`★`) are stored locally in `config/print_catalog.json` (keyed by filename, so a tagged model keeps its tag and favorite star across your fleet).
- Your catalog is included automatically when you use **Settings -> Export Backup** / **Import Backup**, and is never overwritten during updates.

---

## 3. How Reprint Works (Logic & Safeguards)

When you click **Reprint** on a history row:

1. **Availability Check (UI & Backend):**
   - The **Reprint** button is disabled if the file no longer exists on the printer (`exists: false`) or if the printer is `offline`, `printing`, or `paused`.
   - On the backend (`POST /api/printer/{id}/reprint`), CSRF protection (`X-Fleet-Control: 1` + same-origin check) is enforced, and Moonraker's live `print_stats.state` is re-checked right before sending the start command.
2. **Filament Pre-Flight Check (Before Confirmation):**
   - Before you confirm, QIDI Fleet Control inspects the G-code's slicer metadata (`used_extruders`, `filament_type`, `preset_colours`) and compares each required slot against the **live QIDI Box state**:
     - **MATCH (green):** Required slot has a spool inserted and its material matches the G-code (e.g. `PETG` == `PETG`).
     - **COLOR (yellow):** Material matches, but the spool color changed since the original print.
     - **MISMATCH (red):** The material currently in that slot does **not** match the G-code (e.g. G-code expects `PETG` at 255°C, but `PLA` is loaded!).
     - **EMPTY (red):** The required QIDI Box slot is currently empty.
     - **VERIFY / CHECK:** Printer has no QIDI Box or G-code has no filament metadata — verify your loaded spool manually.
3. **Native Start Command:**
   - Only after you explicitly click **Start Print** in the confirmation modal does the backend call Moonraker's native endpoint:
     ```text
     POST http://<PRINTER_IP>:<MOONRAKER_PORT>/printer/print/start?filename=<FILENAME>
     ```
   - The printer runs the exact saved G-code file with its original temperatures, speeds, and tool/slot assignments (`T0`–`T3`). **QIDI Fleet Control does not modify or re-slice the G-code.**

---

## 4. Important Limitations to Keep in Mind

- **Material & Temperature Safety:** Because the saved G-code is started as-is, never ignore a red **MATERIAL MISMATCH** warning unless you intentionally want to override it.
- **No Automatic Bed-Clear Detection:** The printer cannot verify whether the previous part was removed from the build plate. Always visually check the bed (or live camera) before clicking **Start Print**.
- **Spoolman Slot Mapping:** If you swapped spools in your QIDI Box since the last print, update the slot assignment in the dashboard before reprinting so Spoolman tracks filament usage against the correct spool.
