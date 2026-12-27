# FF7 60 FPS for Linux

A single script that sets up **Final Fantasy VII (2026 edition)** on Linux with [FFNx](https://github.com/julianxhokaxhiu/FFNx), 60 FPS and a PlayStation look. It does not need 7th Heaven or an extra Wine prefix.

- Fields, menus and the world map run at 60 FPS.
- Battle models keep their original 15 FPS poses, for a "stop-motion" look, while the camera and menus stay at 60 FPS. Fluid 60 FPS battles are available as an option.
- The image is rendered at 320x240 with 1990s TV colors. You can turn this off.
- Everything can be undone with one command.

## Requirements

- Final Fantasy VII, 2026 edition, installed through Steam. For GOG, see [below](#gog).
- Python 3.9 or newer. Nothing else to install.
- The `.iro` file of [15 FPS Battle Animations](https://www.nexusmods.com/finalfantasy7/mods/138), downloaded from Nexus Mods. Its author does not allow re-uploads, so it is not included here.

## Install

1. Start the unmodified game once, then close it. Back up your saves.
2. Put `ff7-60fps-linux.py` and the `.iro` file in the same folder.
3. Open a terminal in that folder and run this, using the name of your `.iro` file:

   ```bash
   python3 ff7-60fps-linux.py install "15 FPS Battle Animations.iro"
   ```

4. In Steam, right-click the game, open **Properties > General > Launch Options**, and paste the line printed by the script.

For fluid battles instead, no `.iro` is needed:

```bash
python3 ff7-60fps-linux.py install --smooth-battles
```

## Update

Run the same `install` command again. It downloads the latest stable FFNx and keeps your current `FFNx.toml`. To update the 15 FPS mod, download the new `.iro` and use that file in the command.

## Uninstall

```bash
python3 ff7-60fps-linux.py uninstall
```

Then clear the launch options in Steam.

## Options

| Option | What it does |
|---|---|
| `--smooth-battles` | Uses fluid 60 FPS battle animations instead of the 15 FPS look |
| `--no-fix-fields` | Leaves out the fixes for six field maps that misbehave at 60 FPS |
| `--stock-settings` | Keeps FFNx's default settings, changing only the frame rate |
| `--reset-settings` | Replaces your current `FFNx.toml` with a fresh one |
| `--game DIR` | Sets the game folder, if it is not found automatically |
| `--ffnx-zip FILE` | Uses an `FFNx-Steam-*.zip` you already downloaded |
| `--mod-zip FILE` | Uses a source zip of `ff7-60fps-mod` you already downloaded |

If the game is already set up and you want FFNx's defaults, use `--stock-settings` and `--reset-settings` together.

### Default settings

On a fresh install, the script changes these options in `FFNx.toml`:

| Setting | Effect |
|---|---|
| `ff7_fps_limiter = 3` | 60 FPS (always set) |
| `borderless` | Borderless fullscreen |
| `ff7_psx_mode` | 320x240 rendering, like the PlayStation |
| `enable_ntscj_gamut_mode` | Colors of 1990s Japanese TV sets |
| `enable_analogue_controls` | Analog movement and battle camera |
| `enable_auto_run` | Walk or run depending on how far the stick is tilted |
| `enable_steam_achievements` | Steam achievements |

To change them, edit `ff7/workingdir/FFNx.toml` in the game folder, or the `SETTINGS` list at the top of the script.

`ff7_psx_mode` overrides internal resolution, aspect ratio, antialiasing and texture filtering. Turn it off if you want to use those options.

## GOG

Give the script the game folder:

```bash
python3 ff7-60fps-linux.py install "15 FPS Battle Animations.iro" --game "/path/to/the/game"
```

Ignore the Steam step at the end. In Heroic or Lutris, set the executable to `ff7/workingdir/ff7_en.exe` and the working directory to `ff7/workingdir`.

## Known limitations

- The game runs through the classic executable that ships with the 2026 edition. The new launcher and its extra features, such as the speed boosters, are not available.
- Saves made in the unmodified 2026 version may not show up. Check before continuing a long playthrough.
- Knights of the Round does not animate correctly with 15 FPS Battle Animations, according to that mod's page.
- The six field map fixes are in English. The script skips them if `FFNx.toml` is already set to another language. If you change the language later, run `install` again.
- Pre-rendered videos keep their original frame rate.

## How it works

The script downloads FFNx and the 60/30 FPS Gameplay mod, then copies them into `ff7/workingdir` in the game folder. FFNx reads the animation files from its `direct` folder, so no mod manager has to run. The battle files are unpacked from the `.iro`.

New files are recorded and replaced files are backed up, so `uninstall` can restore the previous state. A small launcher, `play-60fps.sh`, makes Steam start the classic executable inside the game's usual Proton prefix.

## Troubleshooting

If the game does not start, open an issue with:

- your distribution and Proton version;
- the full output of the script;
- the file `ff7/workingdir/FFNx.log`.

## Credits

This repository contains none of the files from these projects:

- [FFNx](https://github.com/julianxhokaxhiu/FFNx), by Julian Xhokaxhiu and contributors
- [60/30 FPS Gameplay](https://github.com/tangtang95/ff7-60fps-mod), by Vertex2995, Obesebear and Kaldarasha, maintained by tangtang95
- [15 FPS Battle Animations](https://www.nexusmods.com/finalfantasy7/mods/138), by Reaccount

The `.iro` format support is based on the behavior of [7th Heaven](https://github.com/tsunamods-codes/7th-Heaven).

This script was written with AI assistance (Claude).

## License

[MIT](LICENSE). This license covers the script only. FFNx and the mods have their own terms.

This is an unofficial fan project, not affiliated with Square Enix. You need a legal copy of the game.
