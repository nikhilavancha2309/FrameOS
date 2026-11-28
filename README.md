# FrameOS v0.1 (Milestone 1)

Fullscreen GTK3 photo frame for the Lenovo Miix 3-830 on antiX 26.1 (32-bit).

## Install (on the tablet)
    cd ~/FrameOS
    ./scripts/install.sh            # checks dependencies, creates folders
    ./scripts/install.sh --autostart  # also start FrameOS at login

## Run
    ./scripts/launch.sh --windowed --debug   # first test, in a window
    ./scripts/launch.sh                      # fullscreen kiosk

## Controls
- Swipe left/right: next/previous photo (slideshow timer restarts)
- Tap: show/hide clock, date and shading
- Hold the top-left corner for 1.5 s: exit to the desktop (Esc also works with a keyboard)

## Settings: data/settings.json (created on first run)
photo_dir, interval_seconds (min 5), shuffle, show_clock, show_date,
time_format ("24h"/"12h"), date_format (strftime), show_overlay.
Missing or corrupt values fall back to defaults; a corrupt file is saved as settings.json.bak.

## Logs
~/.local/share/frameos/logs/frameos.log and launch.err

## Troubleshooting
- "No photos found": copy JPG/PNG files into ~/FrameOS/photos (subfolders work).
- Install script reports missing modules: run the apt command it prints.
- Autostart does nothing after reboot: add `~/FrameOS/scripts/launch.sh &` to
  ~/.desktop-session/startup (antiX's usual startup file; not verified for this build).
- Photos look rotated: EXIF orientation is not handled yet (planned for Milestone 2).

## Not in v0.1
Transitions, quick menu, weather, calendar, audio, alarms, settings UI, chess.
