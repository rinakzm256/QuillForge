# QuillForge Final
The Final Deliverable Repo for QuillForge

================================================================================
QUILLFORGE - QUICKSTART & USER GUIDE
================================================================================

QuillForge is a 100% offline 2D life-simulation game and distraction-free CRT
word processor built in Python and Pygame. Accept writing contracts, draft
manuscripts locally, earn coins, and restore the Town Library.


1. REQUIREMENTS
--------------------------------------------------------------------------------
- Python 3.10 or higher (built and tested on Python 3.13)
- Third-party Python packages:
  * pygame
  * pytmx

(All other dependencies—including sqlite3, json, re, and math—are part of the
Python Standard Library. No internet connection or local AI models required.)


2. INSTALLATION & RUNNING FROM SOURCE
--------------------------------------------------------------------------------
1. Download or clone the repository and open a terminal in the project root
   folder (the directory containing main.py).

2. (Optional) Create and activate a virtual environment:
   Windows:
     python -m venv venv
     venv\Scripts\activate
   macOS / Linux:
     python3 -m venv venv
     source venv/bin/activate

3. Install the required packages:
   pip install pygame pytmx
   (Or, if requirements.txt is present: pip install -r requirements.txt)

4. Launch the game:
   python main.py


3. RUNNING THE STANDALONE EXECUTABLE (WINDOWS)
--------------------------------------------------------------------------------
If you downloaded a packaged release build instead of the raw source code:
1. Extract the entire zip archive into a folder.
2. Double-click QuillForge.exe to launch.
   (Keep QuillForge.exe inside its extracted folder so it can locate the
   bundled assets/ and data/ directories and write local save files.)


4. CONTROLS & GAMEPLAY BASICS
--------------------------------------------------------------------------------
Overworld Controls:
- Move:                W / A / S / D  or  Arrow Keys
- Interact:            E  (use near your PC desk, bookshelf, or townsfolk)
- Toggle Fullscreen:   F11  or  Alt + Enter
- Close Menus/Overlays: ESC

Inside the CRT Terminal (Press E at the PC Desk):
- Job Board Tab:       Browse available writing contracts and accept up to 3
                       into your active queue.
- Editor Tab:          Write your draft, track live word count and required
                       keywords, save local .txt files, and submit for grading.
- Community Tab:       Spend earned coins on Town Library restoration projects.

Developer Debug Shortcuts (Optional):
- F2:                  Toggle collision hitbox overlay
- F3:                  Toggle Debug HUD / telemetry overlay
- F1 / F4 - F9:        Debug triggers (reroll contracts, autofill test drafts,
                       inject coins/EXP, or reset save slots)


5. WHERE YOUR FILES & SAVES ARE STORED
--------------------------------------------------------------------------------
- Career Save Slots:   data/saves/save_slot_1.db through save_slot_3.db
- Active Drafts:       data/in_progress/  (standard .txt + .meta.json sidecars)
- Published Works:     data/portfolio/    (readable in-game via your bookshelf)

All manuscripts remain plain-text .txt files on your computer that you can open,
back up, or edit anytime outside the game.
================================================================================