# Unlimited Crafting Storage Range

Crafting stations (the workbench and the other crafting stations) normally only use storage boxes that stand right
next to them. With this mod they use the items in **every** storage box, chest and crate you have placed, at any
distance. Crafting takes the materials out of whichever box holds them, and from your bag if the boxes run short.

No buttons: install it and craft as usual.

## Install

- **Pokopia Editor:** open **Mods** and press **Install**, then tick **Unlimited Crafting Storage Range** in the
  game's Properties → Add-Ons.
- **Emulator (Eden, Yuzu and forks):** copy the `0400A3A01EE4C000` folder into the emulator's `load` folder
  (right-click the game → Open Mod Data Location), then tick **Unlimited Crafting Storage Range** in the game's
  Properties → Add-Ons.
- **Switch with Atmosphère:** copy the `atmosphere` folder to the root of the SD card.
- **Recompia (PC port):** use `recompia_unlimited_crafting_storage_range-1.2.0.pkmod` instead
  ([install steps](../../recompia/unlimited-crafting-storage-range/README.md)).

It works together with Play as Pokemon.

This mod was called **Craft from Storage** in its test builds. Installing it from the editor removes that copy; by
hand, delete the old `Craft from Storage` folder first.

## Notes

- For game 3.0.0 (build 24B7F2793553D9D2) and 2.0.x (update 655360, build 76A489F3BD3642FA); the files for both are
  installed side by side. On other versions it is not applied. The 3.0.0 version (1.2) passes its offline tests but is
  not tested in an emulator yet.
- Counts storage boxes, chests, crates, big storage boxes and Portal Pods (1.1). Other furniture with slots is left alone.
- While you use a crafting station, a box far away may show as in use.
- Not tested in multiplayer.

## How it works

The game keeps a short list of the boxes a station may use, filled by a scan of the blocks right around the
station (main+0x7514E0, at most 4 boxes). After that scan the patch turns the list into "every box of this kind"
entries, and wraps the two functions that turn a list entry into item slots (main+0x5B1C84 for counting,
main+0x2EE4BC for checking and taking) so they cover all placed boxes. The code lives in unused padding after the
game's code (main+0x2749C00), clear of Play as Pokemon's patch. These addresses are 2.0.x's; both versions are built
from [src/crafting.s](src/crafting.s) by [src/build_emulator.py](src/build_emulator.py).
