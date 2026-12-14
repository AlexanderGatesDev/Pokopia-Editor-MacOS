# To do

Updated 2026-12-11 (after 1.11.0).

## Mods
- **Port both mods to game 3.0.0** (Play as Pokemon, Unlimited Crafting Storage Range): waits for Modtopia's 3.0.0
  update. Every hook address is for 2.0.1 (build 655360). Then remove the "2.0.x only" note on the Mods page and in
  the README.

## Game 3.0.0 / Dazzling Decorations: left out of 1.11.0
- Photo stickers and trendy pic scores.
- Cloud Islands.
- Ditto's current look.
- Accessory colours (Residents page shows which accessory, not its colour).
- **Item icons for 136 of the 334 new items** (sweet furniture, studio lights, stickers, prints, gifts, magazines…):
  their item record gives no sprite (`data/item_menuicon.bin` = 0), so the Bag shows placeholders. Find where the game
  takes their icons from.
- 3D models for some new objects (for example the soft dice and log seesaw): they show as icon cards.

## Island Map: bugs and checks
- **Object paint parts 2 and 3 are one bit off.** The game reads them at bits 9 and 14 of the `extra` word
  (2.0.1 main+0x1AC730); `pack_paint` / `unpack_paint` write bits 8 and 13. The map hides Part 2 / 3 for now. Fix the
  shifts, then test in game and show them again.
- **Placed beds, chairs, lights: gimmick flag.** Extra bit 28 (0x10000000) is set by the game when it registers the
  object's gimmick (main+0x774F80). Beds placed by the editor sleep fine without it (test_300_D), but other
  gimmicks may need it: check if a problem shows up.
- **Moved functional items stop working** (issue 15): prefab houses (cottage), windmills, furnaces. Residents cannot
  move into a moved prefab house. Probably the house / gimmick records elsewhere in the save still point at the old
  place.
- **Glass windows don't connect** when placed next to each other (issue 15): the game joins them when it places
  them; the editor does not.
- **Too many of some items crash the game on load** (issue 15, for example the Wireless Power Transmitter Switch).
  The reporter offered the save. Find the per-item limit and enforce it.
- Blocks with a direction (stairs, slopes) may need their direction bits turned when a blueprint is pasted turned.
- **Check in game:** `test_saves/test_map_H_3d_edits` (wall, overhang, tunnel, raised platform, torch in tunnel) and
  `test_saves/test_map_G_new_tools` (one-layer blocks, bucket fill, object paint, copied house and habitat, resident
  moved into a free habitat).

## Island Map: 3D view
- Block ids the game does not name (235, 144, 335, 2027, 2033) are plain blocks. Stairs and slopes are full cubes.
  Big buildings with an item icon are a standing icon card.
- Item -> model matches not checked by eye are about half right (`data/object_models.json`, scripts in `re/models`);
  about 370 still unchecked. The rule the game uses was not found.
- Dyed furniture shows its grey base texture.

## Feature requests
- **Issue 15:** hover tooltip (height, coordinates, colour) · "go to this layer height" on right-click · search filter
  for blocks and items on the map · replace all of one block · visible water sources · walkable-area overlay ·
  Place Objects grouped by catalogue · arrow keys follow the 3D camera · clearer toolbar (File / Tools / Options /
  View, bigger Save, shortcut letters in tooltips).
- **Issue 15:** let the regular Tangrowth move to the main islands.
- **Issue 16:** add a Pokémon straight to the residents list (a new villager record). Part of the record is not
  decoded yet; residents already in the save can be moved into any finished habitat.

## Release
- 1.11.0 is a draft on GitHub: publish it, then answer issues 15 and 16.
