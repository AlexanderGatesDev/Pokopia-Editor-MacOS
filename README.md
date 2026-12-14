<div align="center">

<img src="data/app.png" width="128" alt="Pokopia Editor icon">

# Pokopia Editor

**Edit your Pokopia save: bag, residents, moves, emotes, wardrobe, collection and your islands. Install game mods.**

[![Download](https://img.shields.io/github/v/release/cycalo/Pokopia-Editor?label=Download&style=for-the-badge&color=2ecc71)](https://github.com/cycalo/Pokopia-Editor/releases/latest)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?style=for-the-badge&logo=windows&logoColor=white)
[![macOS](https://img.shields.io/badge/macOS-build%20from%20source-555555?style=for-the-badge&logo=apple&logoColor=white)](#build-for-macos)
![Pokopia](https://img.shields.io/badge/Pokopia-2.0.x%20%7C%203.0.0-e74c3c?style=for-the-badge)

<img src="docs/screenshots/island-3d-hero.png" width="49%" alt="The Island Map in 3D, with the game's own models">
<img src="docs/charizard_fly.gif" width="49%" alt="Play as Pokemon: flying around town as Charizard">

</div>

---

## 🚀 Getting started

1. **Windows:** [Download `PokopiaEditor.exe`](https://github.com/cycalo/Pokopia-Editor/releases/latest). **Mac:** [Build the macOS app](#build-for-macos).
2. **Close your emulator.**
3. **Double-click Pokopia Editor.** It looks for your save automatically.

Supported emulators: **Eden · Yuzu · Suyu · Sudachi · Citron · Torzu · Ryujinx**.
On macOS, the editor also finds **NXNative** saves in `~/Library/Application Support/nxnative/0400A3A01EE4C000/save`.
It edits 2.0.x and 3.0.0 saves in their original format, even when only some islands have been upgraded.
This port includes [upstream v1.12.0](https://github.com/cycalo/Pokopia-Editor/commit/29c2c2548fe2dabfefca85042ffea4778a6053c3):
the Dazzling Decorations items and quests, resident accessories, drone camera and item-search upgrades, and mods for both game versions.
If your save isn't found, click **Open → Browse for a folder**.
[Recompia](https://github.com/Dittobyte/Recompia) saves are found automatically too; choose which one opens at start on the Overview page.

> [!NOTE]
> If Windows shows _"Windows protected your PC"_, click **More info → Run anyway**.
> The warning appears because the app is new and unsigned.

### Build for macOS

On macOS 15 or newer, run these commands from the repository folder with a native Python 3.13 installation:

```bash
python3 -m venv .build-venv
.build-venv/bin/python -m pip install -r requirements-macos-build.txt
.build-venv/bin/python -m PyInstaller --noconfirm PokopiaEditor.spec
open "dist/Pokopia Editor.app"
```

You can move the whole **Pokopia Editor.app** into **Applications**. It includes Python, Qt, and the Metal shaders;
no separate runtime is needed to use it. The build targets the architecture of the Python running it (arm64 on
Apple Silicon with native Python). It is ad-hoc signed for local use, not Developer ID signed or notarized.

Settings and built game models live in `~/Library/Application Support/Pokopia Editor/`, outside the app.
Use **⌘** in place of **Ctrl** for editor shortcuts on the Mac.

---

## ✨ What you can do

The pages are grouped by what you want to change: your **Save**, your **Player**, your **Island**, and **Extras**.

|     | Page                                 |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| :-: | ------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 🏠  | **Overview**                         | Rename your player, see your stats, choose which save opens (emulator or Recompia), and use one-click actions: max friendship, learn every emote, unlock the wardrobe                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| 📷  | **Photos**                           | Browse your in-game album and export full-size photos                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| 🛟  | **Backups**                          | Make, compare, restore and delete backups                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| 🎒  | **Bag**                              | Browse and search every item in the game by category, then drag or double-click it into your bag. Swap slots, copy with Ctrl, set amounts and colours. Expansion Pass and event items are tagged and can be filtered                                                                                                                                                                                                                                                                                                                                                                                                               |
| 👕  | **Wardrobe**                         | Unlock any outfit or hairstyle, or all of them at once, including the Expansion Pass ones                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| ✨  | **Moves & Emotes**                   | Learn or unlearn with a click, then set up your move and emote wheels                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| 🗺️  | **Island Map**                       | Edit your islands in 2D or **3D**: move, place, grab, copy and paste objects, paint paths with brushes, boxes or a bucket fill, raise or flatten the ground, and build up to 277 habitats, including Dazzling Decorations. Paint blocks in 18 colours. In 3D, put blocks on any face, dig tunnels and drag objects onto platforms. Work one layer at a time, save builds as blueprints and whole islands as layouts, and see which way everything faces. Dye furniture and move residents between habitats <sub>(experimental)</sub>. Export as PNG. |
| 💛  | **Residents**                        | Set friendship, see when you met each resident, and find their home on the map                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| 📜  | **Quests** <sub>(experimental)</sub> | See where every quest stands and finish one that is stuck, for example after Link Play. Wasteland quest names mapped by MrGrangerplays                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| ⭐  | **Collection**                       | Complete the Pokédex, Habitat Dex, recipes, item list, Human Records, Ancient Artifacts, Highlight Reel, and photo frames and filters, one at a time or all at once. Turn on upgrades and set your Life Coins                                                                                                                                                                                                                                                                                                                                                                                                                      |
| 🧩  | **Mods**                             | Install game mods: Play as Pokemon, Unlimited Crafting Storage Range                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| 🔧  | **Advanced**                         | Raw save flags and other values that aren't checked yet. Locked until you unlock it                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |

Theme, narrow sidebar (`Ctrl+B`), update checks, the backup and game-file folders, and help are on the **Settings** page (bottom of the sidebar, `Ctrl+,`).

<table>
  <tr>
    <td><img src="docs/screenshots/island-3d.png" alt="Island Map in 3D"></td>
    <td><img src="docs/screenshots/island-map.png" alt="Island Map in 2D"></td>
  </tr>
  <tr>
    <td align="center"><b>Island Map: 3D</b></td>
    <td align="center"><b>Island Map: 2D</b></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/bag.png" alt="Bag"></td>
    <td><img src="docs/screenshots/wardrobe.png" alt="Wardrobe"></td>
  </tr>
  <tr>
    <td align="center"><b>Bag</b></td>
    <td align="center"><b>Wardrobe</b></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/residents.png" alt="Residents"></td>
    <td><img src="docs/screenshots/moves.png" alt="Moves & Emotes"></td>
  </tr>
  <tr>
    <td align="center"><b>Residents</b></td>
    <td align="center"><b>Moves & Emotes</b></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/collection.png" alt="Collection"></td>
    <td><img src="docs/screenshots/mods.png" alt="Mods"></td>
  </tr>
  <tr>
    <td align="center"><b>Collection</b></td>
    <td align="center"><b>Mods</b></td>
  </tr>
</table>

---

## 🧩 Mods

> Both emulator and SD-card packages include files for **3.0.0 and 2.0.x**. Upstream has not tested the 3.0.0 files in an emulator or on a console. The separate Recompia packages target Windows and Linux and require **Recompia 0.25.4 or newer**.

<img src="docs/transform_demo.gif" width="600" alt="Turning into Mewtwo, Lugia, Heracross and Flareon, then back into the player">

### Play as Pokemon <sub>(experimental)</sub>

Turn into any Pokémon in Pokopia. Use their abilities: flying Pokémon can fly, and Grow, Burn, Water and Generate Pokémon can use their ability. Works in co-op / Link Play: every player needs the mod installed.

1. On the editor's **Mods** page, press **Install**.
2. Restart the game and tick **Play as Pokemon** in its Properties → Add-Ons.
3. In the game, press **ZL + L3** to transform. Use **ZL + D-pad Left / Right** to choose a Pokémon, or pick one on the Mods page before installing.

| Press                                                  | Does                                                                                                        |
| ------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------- |
| **ZL + L3** (left stick click)                         | Transform; press again to turn back                                                                         |
| **ZL + D-pad Left / Right**                            | Previous / next Pokémon (not while holding an object: they rotate it)                                       |
| **ZR** as a flying Pokémon                             | Take off, hold to rise                                                                                      |
| **ZL** while flying                                    | Descend; hold on the ground to land                                                                         |
| **ZL + ZR** while flying                               | Drop out of the air                                                                                         |
| **ZR** (Pokémon that can't fly) or **ZL + D-pad Down** | Use the Pokémon's ability: Grow, Burn, Water or Generate                                                    |
| **A**                                                  | Open doors, craft, open boxes and the bag, pick things up, build and headbutt fruit trees, as a Pokémon too |
| **ZL** / **ZR** while swimming                         | Dive / rise again                                                                                           |
| **Y** facing a resident wearing accessories            | Remove accessories while transformed (game 3.0.0)                                                           |
| **Left stick click** while moving                      | Sprint (Recompia only)                                                                                      |

- The new forms are available only in Pokopia 3.0.0. If you have emulator or SD-card mod 1.7.14 through 1.7.19, update it: upstream fixed a game startup fault in those versions.
- **Transform** on the Mods page is Windows-only and needs the emulator on the same PC. On Mac or console, pick the Pokémon before installing or use the in-game button combos.
- Tilt the left stick all the way to fly or swim fast. A Pokémon doesn't drown, and Dive works while you're transformed.
- **Experimental forms**, below the Pokémon list, turn you into things like the Master Ball.

**Without the editor:** `z-PlayAsPokemon-emulator-1.9.3.zip` from the [latest release](https://github.com/cycalo/Pokopia-Editor/releases/latest) (unzip into the emulator's `load` folder) or `z-PlayAsPokemon-SD-card-1.9.3.zip` (Atmosphère, untested). You start as Ditto; [how to start as another Pokémon](mods/play-as-pokemon/README-standalone.md#change-the-pokémon).

**Recompia:** copy `recompia_play_as_pokemon-1.9.4.pkmod` (from the [latest release](https://github.com/cycalo/Pokopia-Editor/releases/latest)) into Recompia's `mods` folder. F4 or ZL + L3 transforms and turns back; F3 or ZL + R3 opens the Pokémon list; ZR or ZL + D-pad Down uses the Pokémon's ability (Grow, Burn, Water, Generate). Pokémon move at 1.5 times their own speed and sprint at 2 times, and the game no longer runs out of graphics memory at 4K. [Install steps](recompia/play-as-pokemon/README.md).

More details: [mods/play-as-pokemon](mods/play-as-pokemon/).

### Unlimited Crafting Storage Range

Crafting stations use the items in every storage box, chest, crate and Portal Pod you have placed, at any distance, not only the boxes right next to them. No buttons.

1. On the editor's **Mods** page, press **Install**.
2. Restart the game and tick **Unlimited Crafting Storage Range** in its Properties → Add-Ons.

- For game 3.0.0 and 2.0.x (update 655360). Works together with Play as Pokemon.
- Not tested in multiplayer.

**Without the editor:** `z-UnlimitedCraftingStorageRange-emulator-1.2.0.zip` from the [latest release](https://github.com/cycalo/Pokopia-Editor/releases/latest) or `z-UnlimitedCraftingStorageRange-SD-card-1.2.0.zip` (Atmosphère, untested).

**Recompia:** copy `recompia_unlimited_crafting_storage_range-1.2.0.pkmod` (from the [latest release](https://github.com/cycalo/Pokopia-Editor/releases/latest)) into Recompia's `mods` folder. Windows and Linux. [Install steps](recompia/unlimited-crafting-storage-range/README.md).

More details: [mods/unlimited-crafting-storage-range](mods/unlimited-crafting-storage-range/).

---

## 🛡️ Your save is safe

- 💾 **Automatic backup** before every save, in `Documents\Pokopia_Save_Backups`
- 👀 **See every change** before it's written
- ↩️ **Undo / redo** everything, or restore any backup from the Backups page
- ⚠️ **Emulator check**: you get a warning if the emulator is still running
- 🔄 If the game saves while the editor is open, press **F5** to reload

---

## ⌨️ Shortcuts

| Keys         | Action      |     | Keys     | Action   |
| ------------ | ----------- | --- | -------- | -------- |
| `Ctrl+O`     | Open a save |     | `Ctrl+Z` | Undo     |
| `Ctrl+S`     | Save        |     | `Ctrl+Y` | Redo     |
| `Ctrl+F`     | Search      |     | `F5`     | Reload   |
| `Ctrl+1`–`9` | Switch page |     | `Ctrl+,` | Settings |

On the Island Map:

| Keys                           | Action                                                          |     | Keys                    | Action                                    |
| ------------------------------ | --------------------------------------------------------------- | --- | ----------------------- | ----------------------------------------- |
| `V` `P` `T` `B` `H` `S` `I`    | Select, Place, Habitat, Paint, Height, Blueprints (paste), Pick |     | `L`                     | One layer at a time on or off             |
| `Ctrl+C` / `Ctrl+X` / `Ctrl+V` | Copy, cut, paste (works across islands)                         |     | `Page Up` / `Page Down` | Layer up or down (raise or lower a paste) |
| `Shift`-drag                   | Box-select a build (with its walls and floors)                  |     | `Alt` + wheel           | Layer up or down                          |
| `Shift`-click                  | Paint a straight line                                           |     | `[` `]`                 | Brush size                                |
| `R`                            | Turn                                                            |     | `Esc`                   | Stop, or clear the selection              |
| `3`                            | 3D view on or off                                               |     | Right-click an object   | Grab or copy it (left click puts it down) |

In the 3D view every tool works as on the map. Paint ground offers **Put blocks** (on the face you click: on top to
build up, on a side to build out), **Remove blocks** (the block you click) and **Paint ground**; a stroke or box stays
at the height it started at, and right-click does the opposite. Objects are placed where you point (also in caves and
on platforms) and dragged along the height they stand at. Drag to turn around (`Alt`-drag while a tool covers the
island), right-drag or middle-drag to move, wheel to zoom towards the pointer, double-click to look at a spot
(Select), `W` `A` `S` `D` and `Q` `E` to move (`Shift` faster; so `S` does not pick Blueprints there), `Home` to see
the whole area.

**Game models.** The 3D view draws placed objects as the game's own 3D models. They are not part of the editor: it
builds them once from your own copy of the game, in the background (about 30 seconds; nothing is downloaded and the
game files are only read), and again by itself after a game update.

- **Recompia:** nothing to do, the editor finds your game files through Recompia's settings.
- **Eden or another emulator:** an NSP / XCI file has no folder to read, so dump it once (Eden: right-click Pokopia,
  **Dump RomFS**, with the latest update installed), then pick that folder when the editor asks, or later with
  **Game files…** on the 3D view's card.

The **Game models** switch turns them off (icons and boxes, as before). The models are kept in
`%APPDATA%\Pokopia Editor\models` on Windows or `~/Library/Application Support/Pokopia Editor/models` on Mac
(`models_cache` when running from source). Which model goes
with which item was worked out by comparing renders of every model with the item icons (`data/object_models.json`):
the most placed items were checked by eye; the rest are right about half the time. Items without a model
(grass, flowers, loose materials and some building parts) keep their icons and boxes.

---

<details>
<summary><b>🛠️ Running from source</b></summary>

<br>

On Mac, follow [Build for macOS](#build-for-macos) through the dependency installation, then run
`.build-venv/bin/python pokopia_gui.py` instead of PyInstaller. On Windows, use Python 3:

```bash
py -m pip install PySide6-Essentials pillow
py pokopia_gui.py
```

Command line tool: `py pokopia_cli.py --help`

Build the exe:

```bash
py -m pip install pyinstaller
py -m PyInstaller PokopiaEditor.spec --noconfirm
```

The exe stores its settings in `%APPDATA%\Pokopia Editor`.

</details>

<div align="center">
<sub>Save editor built with data from <a href="https://github.com/berichan/PokoHex">PokoHex</a>
</div>
<div align="center">
<sub>Released under the <a href="LICENSE">GNU General Public License v3.0</a>. Pokémon names, icons and other game assets belong to Nintendo, Game Freak and The Pokémon Company. Fan-made tool, not affiliated with them.</sub>
</div>
