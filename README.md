# CP-2 Weekly Report Builder

Desktop app that turns the Ignition **AlarmHistory** export and the OEE **Dive Deep** export
into the CP-2 HTML report (4 pages, or 6 pages with a week-over-week comparison).

## Files
| File | Purpose |
|---|---|
| `gui.py` | The window (tkinter). Start here. |
| `report_core.py` | Reads the .xlsx/.csv exports, builds pages 1-2, saves the HTML. |
| `extra_pages.py` | Page 3 (every alarm by active time) and page 4 (OEE by MP). |
| `compare_pages.py` | Pages 5-6 (this week vs the compare week). |
| `requirements.txt` | Python packages needed. |
| `build_exe.bat` | One-click build of the .exe on Windows. |

## Using it
1. Under **This week**, pick the AlarmHistory export and the Dive Deep export (.xlsx or .csv).
2. Leave **Compare against another week** ticked and pick that week's two files, or untick it for a 4-page report.
3. Press **Build report**. It is saved as `CP2_Report_Week<NN>.html` in the same folder as this week's AlarmHistory file.

The week number comes from the Dive Deep file. A multi-week Dive Deep file is fine for the compare week:
the app uses the latest week before this week. CP-1 alarms are filtered out automatically.

## Run without building an exe
```
pip install openpyxl
python gui.py
```

## Build the .exe (Windows)
1. Install Python 3.10+ from python.org and tick **Add python.exe to PATH**.
2. Copy this folder to the PC and double-click `build_exe.bat`
   (or run the commands inside it from a Command Prompt).
3. The program is `dist\CP2_Report_Builder.exe`. That single file is all you need to share.

The exe must be built on Windows; PyInstaller can't make a Windows exe from Linux or Mac.
If antivirus or SmartScreen blocks the new exe, choose "More info > Run anyway" or ask IT to allow it.
