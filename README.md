# FrameOS v0.2 - widget dashboard (768x1024 portrait)

Clock/date, photo slideshow, month calendar, weather, alarm and a YouTube launcher,
laid out to fit exactly 768x1024. GTK3 + Python 3 only.

## Update an existing install
    cd ~ && rm -rf FrameOS.old && mv FrameOS FrameOS.old   # keeps your old photos
    unzip FrameOS-v0.2.zip && cp FrameOS.old/photos/* FrameOS/photos/ 2>/dev/null
    cd FrameOS && ./scripts/install.sh
    ./scripts/launch.sh --windowed --debug

## macOS
Install Homebrew if needed, then run the installer. It installs the GTK dependencies:

    ./scripts/install.sh
    ./scripts/launch.sh --windowed --debug

The installer uses Homebrew's Python so it can find PyGObject. macOS uses `open`
for the YouTube tile and `afplay` for alarm audio.

## Update and restart on the tablet
After pushing changes to the Git remote, run this on the tablet from its
FrameOS checkout:

    frame update

It stops FrameOS if it is running from that checkout, fast-forward pulls the latest
code, and starts the app fullscreen. It will not restart if the pull fails or the
kiosk does not stop. `./scripts/update.sh` remains available if the CLI is not installed.

## Frame command
Run `./scripts/install.sh` from any FrameOS clone. It installs the OS dependencies,
then adds a `frame` command at `~/.local/bin/frame` that points to that clone; it
does not create another clone. Open a new terminal if `~/.local/bin` was just added
to your shell's `PATH`.

    frame start                 # fullscreen kiosk
    frame start --window        # windowed
    frame update                # stop, pull, and restart fullscreen
    frame add key HOLIDAY_KEY    # securely enter the API key
    frame add-pic /path/to/a.jpg
    frame add-pic /path/to/a/folder/
    frame add-pic 'file:///path/to/a.jpg'
    frame add-pic 'https://example.com/a.jpg'

`frame add-pic` accepts JPG, PNG, WebP, or BMP images up to 30 MB. For a folder,
it recursively copies supported images, preserves subfolders, and skips hidden
files and unsupported formats. New photos are copied into the clone's `photos/`.
The holiday API key is stored outside the repository in
`~/.config/frameos/keys.json` with owner-only permissions. You can also pass a key
as the final argument, but the secure prompt avoids putting it in shell history.

## Widgets
- Photo: swipe left/right or tap for the next photo; changes every 60 s.
- Calendar: browse months, select days, and see public holidays. Weekdays use bold
  single-letter labels. Holiday country follows the configured/detected weather
  location, falling back to India. Add an API Ninjas key with `frame add key HOLIDAY_KEY`;
  a dismissible prompt appears while the key is missing. Holiday responses are cached
  under `~/.cache/frameos/holidays/` for 30 days; the refresh button forces an update.
- Weather: current temperature and conditions with today's high/low for the configured location.
- Alarm: starts with no alarms. Tap the tile to add, edit, enable/disable, or remove
  repeating alarms. The tile shows the next active alarm. When one rings, a full-screen
  Snooze (9 min) / Dismiss screen appears; sound rises gently and stops after 5 minutes.
  IT ONLY RINGS WHILE THE TABLET IS ON AND FRAMEOS IS RUNNING: it will not wake a suspended
  or powered-off tablet.
- YouTube: runs the command in settings ("youtube_command") and minimises FrameOS.
  Restore FrameOS from the taskbar after closing the browser.
- Desktop: tap twice to leave FrameOS (Esc also works with a keyboard).

## Settings (`~/.config/frameos/settings.json`)
photo_dir, interval_seconds, shuffle, time_format ("24h"/"12h"), date_format,
alarms (enabled/hour/minute/days, 0 = Monday), youtube_command, weather_location.
Bad or missing values fall back to defaults; a corrupt file is kept as settings.json.bak.
On first launch, settings from the old `data/settings.json` are copied here if no
user settings file exists. Runtime settings are kept outside the repository so updates
do not overwrite local preferences.

Weather refreshes every 30 minutes. Failed requests retry up to 10 times, 30 seconds apart;
after a successful fetch, the last reading remains visible during network failures.
Weather uses Open-Meteo's free forecast API and needs an internet connection.
By default, the app estimates the location from the network's public IP address
using ipapi.co; if that fails, it falls back to Hyderabad, India. Set
`weather_location` to a `City, Country` in `~/.config/frameos/settings.json` to use
a fixed location instead. IP-based detection shares the public IP with ipapi.co.

`frame update` preserves the old settings file before pulling, migrates it when needed,
and restores the repository copy if the pull fails. It stops rather than updating when
Git has unresolved conflicts or staged changes to `data/settings.json`.

## Alarm sound
Linux needs `aplay` (alsa-utils); macOS uses the built-in `afplay`. Check the
volume before relying on the alarm.

## Logs
~/.local/share/frameos/logs/frameos.log and launch.err

## Not yet
ICS events in the calendar, EXIF photo rotation, landscape layout.
