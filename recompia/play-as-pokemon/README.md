# Play as Pokemon for Recompia

The [Play as Pokemon](../../mods/play-as-pokemon/README.md) mod for [Recompia](https://github.com/Dittobyte/Recompia), the PC port of Pokopia. Turn into any Pokémon in Pokopia. Use their abilities: flying Pokémon can fly, and Grow, Burn, Water and Generate Pokémon can use their ability. Works in co-op / Link Play: every player needs the mod installed.

**Game 3.0.0 and 2.0.1, with Recompia 0.25.4 or newer.** Recompia 0.25.0 to 0.25.3 can't load it on game 3.0.0: update Recompia first. Tested in game on 3.0.0. Windows and Linux (x86-64; the Linux library needs glibc 2.17 or newer). The Linux build is untested in game so far.

## Controls

| Press | Does |
|---|---|
| **ZL + L3** (left stick click) or **F4** | Turn into the chosen Pokémon; press again to turn back (F4 since 1.7.18) |
| **F3** or **ZL + R3** | Open the list of all Pokémon and forms: Up / Down move, Left / Right move by 10, L / R jump to the next letter, A or Enter chooses, B or Esc closes |
| **ZL + D-pad Left / Right** | Pick the previous / next Pokémon (A to Z). While transformed you change as soon as you stop flicking through. Not while you hold something to place: the game rotates it with them (1.7.1) |
| **ZR** as a flying Pokémon | Take off; tap to rise a little, hold to keep rising faster |
| **ZL** while flying | Descend the same way; keep holding it on the ground to land |
| **ZL + ZR** held while flying | Drop out of the air (press ZR again to take off) |
| **ZR** (Pokémon that can't fly) or **ZL + D-pad Down** (any) | Use the Pokémon's ability on what is in front of you. Not ZL + D-pad Down while you hold a block or other item: the game raises and lowers it with ZL + D-pad Up / Down (1.7.1) |
| **A** | Open doors, use the crafting bench and boxes, pick things up, as the human does (1.7.0); headbutt a fruit tree so its fruit falls (1.7.1) |
| **Y** facing a resident that wears accessories | Remove Accessories, as the human does (1.9.3, game 3.0.0) |
| **The bag** | Opens while flying too (1.7.1) |
| **Pick up** while flying | Items lying around show their Pick Up prompt while you fly next to them (1.7.12) |
| **Left stick click** while walking | Sprint, as the human does; click again or let the stick go to stop (1.9.4) |
| **Left stick tilted all the way** | Fly and swim at full speed at once (1.7.1) |
| **ZL** while swimming | Dive under the surface; **ZR** rises again, and at the surface does what it does on land (1.7.1) |
| **D-pad Up** facing a resident | Ask it to follow you, as the human does; **hold D-pad Up** to send your followers back (1.7.7) |
| **D-pad Down** | Open the list of your Pokémon's emotes: Up / Down move, Left / Right move by 10, A plays (the list stays open), B closes (1.7.7). The right stick still turns the camera while it is open, and it doesn't open with an item in hand or in the game's menus (1.7.8) |

Keyboard players can change the F3 and F4 keys, and set a key for "turn into" only, "turn back" only and the ability, in the mod's settings.

## Install

1. Copy `recompia_play_as_pokemon-1.9.4.pkmod` into Recompia's `mods` folder (on Windows, next to `pkp.exe`), and remove an older version of it.
2. Open `PokopiaLauncher.exe`, go to **Mods**, and allow the new mod's code when it asks.
3. The first time these hook points are installed, the launcher rebuilds the game once before the next start (a few minutes). Updating from a version older than 1.5.0 rebuilds once more (1.5.0 added the hook point `motion_reset`); 1.6.0 added none; 1.7.0 adds `face`, `chair_use`, `bed_use` and `attach`, 1.7.1 adds `air_menu`, `flag_get`, `can_dive` and `drown`, 1.7.2 adds `place_motion`, 1.7.3 to 1.7.6 add none, 1.7.7 adds `emote` and `remote_motion`, 1.7.8 to 1.7.11 add none, 1.7.12 adds `air_act`, 1.7.13 adds `bag_motion`, 1.7.14 to 1.7.16 add none, 1.7.17 adds `swim_cond`, 1.7.18 to 1.9.1 add none, 1.9.2 adds `gfx_arena` and `gfx_pools`, 1.9.3 adds `undress` (game 3.0.0) and 1.9.4 adds none, so each of those updates rebuilds once more. Then press **Play**.

The game log (`pkp.log`) should show `play_as_pokemon 1.9.4 started` and `[play_as_pokemon] ready: ZL + L3 or F4 turns into Cramorant and back, ...`.

## Choosing the Pokémon

In the launcher's **Mods** page, or in game with **F1 → Mods**:

- **Which list below picks the Pokémon**: `A to L`, `M to Z` or `Experimental forms`. The in-game menu shows at most 256 names in one list, so the Pokémon are split in two.
- **Pokémon, A to L** / **Pokémon, M to Z**: the Pokémon. Default: Ditto.
- **Experimental form**: story objects and the shapes Ditto takes for its moves. The two towers are far larger than the camera expects.

The F3 / ZL + R3 list opens on the Pokémon you are, or the one ZL + L3 would turn you into, and lists only Pokémon and forms: turn back with ZL + L3 (1.7.1). A change made in F1 while you are transformed turns you into the new Pokémon at once. The list and ZL + D-pad Left / Right pick one for this session only: the settings stay as they are.

The other settings switch flying, the Left / Right picking, the name message and using doors and the rest while transformed off.

## Graphics memory at 4K (1.9.2)

The game keeps everything it draws in one block of graphics memory. At 2160p Recompia stops that block at 4095 MB, which is about 550 MB too little. In game 3.0.0 a grown town can fill it while the world loads, and then no Pokémon, resident or object loads any more.

- **1.9.2 fixes it:** the mod gives the block its full size (4652 MB at 2160p). Nothing to set. At 1440p and below nothing changes.
- **Update:** the launcher rebuilds the game once (two new hook points).
- `pkp.log` should show `graphics memory: the pool for textures and models is 4652 MB instead of 4095`.
- **If it is full anyway:** the mod checks for room before it loads a Pokémon. It unloads your last Pokémon first if that helps (you are human for a few seconds). Otherwise you stay human and a message says so: set **Render resolution** to **1440p** or lower and restart.
- If the message says the game **ran out** of graphics memory, its loader has already stopped: save and restart the game.

## Flying

Since 1.5.0 climbing and descending handle like a ship: a tap of **ZR** (or **ZL**) moves you up (or down) a little, about a quarter of a block; holding it speeds up to the top speed; letting go slows you down to a hover. Pressing the other trigger first slows you down, then turns you round. The setting **Flying: top speed up and down** is `Normal` (4 blocks a second) by default, or `Slow` (2.5) or `Fast` (6).

The speeds are now the same at any frame rate. Up to 1.4.0 the mod gave the game one fixed speed every frame, and Recompia shortens the game's step above 60 fps, so how far a press took you changed with the frame rate. The mod now measures in flight how far the game moves you for a given speed and works from that; `pkp.log` notes it (`flying: one unit of vertical speed moves N cm a second`).

**Fast flight at once** (1.7.1): with the left stick tilted all the way, the Pokémon goes straight into its fast flight. Before, it first played its slow flying start for about a second, which felt like lag. With the stick half tilted it still flies slowly. The mod reads both starts from the hover motion's own transitions (`0x0B` with 9 for the slow one, 8 for the fast one) and, at 90% tilt or more, moves a slow start on to the fast one.

## Abilities

A transformed Pokémon can use its town specialty: press **ZR**, or **ZL + D-pad Down** (flying Pokémon keep ZR for flying). It plays the Pokémon's own specialty animation and then acts on what is in front of you:

| Ability | Pokémon | Does |
|---|---|---|
| **Grow** | Bulbasaur, Oddish, Snivy, Rowlet, Corsola, Applin, Turtwig, Petilil, ... (40) | The crops and plants in front of you grow a stage, each once, as when a resident uses Grow |
| **Burn** | Charmander, Vulpix, Torchic, Litwick, Frillish, Fennekin, ... (41) | The object in front of you is burnt: a campfire lights |
| **Water** | Squirtle, Piplup, Marill, Lapras, Mudkip, Horsea, ... (50) | Sludge that is not bubbled yet (Bleak Beach) gets Bubbled, with the Bubble animation. Otherwise the Water Gun: it waters soil and plants, washes bubbled sludge away and puts out burning items in front of you (1.7.13) |
| **Generate** | Pikachu, Pawmi, Mareep, Magnemite, Chinchou, Stunfisk, ... (32) | The light or machine in front of you is powered |

The setting **Ability** is `Auto` by default: each Pokémon uses its own specialty. Pick Grow, Burn, Water or Generate there to use that one with any Pokémon. A Pokémon without one of these says so when you press the button. Flying Pokémon with one of these (Charizard: Burn and Fly) fly with ZR and use the other with ZL + D-pad Down.

Burn, Generate and Bubble act as one of the Pokémon living in the area (the game only lets a town Pokémon light a campfire), so a Pokémon must live where you are. The other specialties (Chop, Crush, Recycle, Search, ...) are not in yet: the game does those inside each Pokémon's job routine, not as an effect the mod can call. Which Pokémon has which specialty is the game's own table since 1.9.0 (it agrees with every entry of the earlier lists, from pokopialab.com and, since 1.7.18, Serebii's for the Bubbly Basin Pokémon and the others those lists missed (Corsola, Dhelmise, the Horsea and Chinchou lines, Mudkip, Popplio, Frillish, Stunfisk, Pincurchin, Feebas, Applin, Hoppip, ...)). Lanturn has two: Generate on a light or machine in front of you, Water otherwise.

Press the button once you have finished transforming: a press during the transformation is ignored (`busy` in `pkp.log`).

`pkp.log` notes each use: `ability Grow: animation started, cell in front (x, y, z) ...` and `worked at` or `nothing at`.

## Swimming and diving (1.7.1)

A Pokémon in deep water swims as the human does, with its own swimming animations, and since 1.7.1:

- **No drowning:** without Dive learnt, the game played the human's drowning (bubbles, a sound, back to the shore). A Pokémon has no drowning motion, so it got stuck. The mod skips that check for a Pokémon (hook point `drown`) and ends a drowning that had already started.
- **Dive works as if learnt** while you're transformed (hook points `flag_get` and `can_dive`): no drowning bubbles, and the camera stays level under water. Your save's Dive is not changed.
- **ZL dives** and **ZR rises** under the surface, ramping up like flying, up to 2.4 blocks a second. Let go and the game floats you back up. At the surface ZR does what it does on land: a flying Pokémon takes off, another uses its ability.
- **Fast swimming:** with the left stick tilted all the way the Pokémon swims fast at once, as for flying.
- **Flying into water:** flying down (ZL) into water switches you to swimming.

`pkp.log` notes `<Pokémon> (form N) swims: no drowning`, `... was drowning: let out` and `flew into the water at ...: swimming`.

**Rising from deep water** (1.7.3 to 1.7.6): turning into a swimmer on the bottom of deep water (or flying down into water and then transforming) left you swimming where you were, and ZR stopped rising long before the surface: the mod had taken some height under water for the surface. Since 1.7.6 the mod reads where the water ends from the world itself (the blocks above you, up to the first air), so deep under water ZR always rises, and only near the top does it take the height where the game holds you for the surface. Roofs and houses under water no longer count as the surface. `pkp.log` notes `the water's top is at ...` and `in the water: ... (deep: ZR rises)`. Tested with three players.

A Pokémon that can't swim in the game (Charizard, for example) is untested in deep water: with drowning skipped it may stay on the bottom. Turn back with ZL + L3 if that happens.

**Totodile couldn't swim** (fixed in 1.7.17): as Totodile you sank and walked on the bottom of deep water, although resident Totodile swim. The game did put you into its swim state, but every way into Totodile's swim animations also checks animation condition 0xAF, which only asks residents and is always false for a player. A new hook point, `swim_cond` (`main+0x6F6150`), answers it for your Pokémon (and other players shown as one) as for a resident that swims. It works for every Pokémon whose animations use that check, not only Totodile. `pkp.log` has no line for it. Tested in game.

**Jumping while swimming forward** (fixed in 1.7.9): only a Pokémon's swim idle has a jump; its moving swim animations have none, so R (jump) did nothing until you stopped. Now R while swimming forward at the surface starts the swim idle's jump itself, with the same upward speed the game gives it (`pkp.log`: `swimming: R while moving: the swim idle's jump (motion N)`).

**Jumping while swimming forward, again** (fixed in 1.7.18): R while moving often still did nothing until you stopped (Totodile, worst after swimming into a wall). Three causes: some moving swims (Totodile's swim into a wall and its held fast swim) can start the walk and run on land, so the mod took one of them for the swim idle, which has no jump; after a jump back into the water the mod often lost where the surface was and refused the jump; and a moving swim rides 10 to 25 cm lower than the still one, beyond the 10 cm the mod allowed. Now only swims count for the idle, and the jump goes within 60 cm of the surface or 160 cm of the water's top (read from the world's blocks). A press refused there is logged: `swimming: R at Y: under water (...): no jump`.

**Jumping out of the water** (1.7.11): the swim jump only rose about half a metre (the game's own swim jump, and the mod's while swimming forward), so Pokémon that swim low in the water couldn't reach the shore. Now it rises as high as the jump on land (`pkp.log`: `swimming: the jump out of the water as high as on land (speed 8.41 -> 13.17)`). Tested in game.

## Headbutting fruit trees (1.7.1)

Headbutting a fruit tree while transformed played the animation, but no fruit fell. The human's Headbutt motion hits the tree at one frame of its animation, and a Pokémon's animation has no such frame. The mod now hits the fruit tree nearest the cell in front of you (within 2 cells) 0.4 seconds after the headbutt starts, with the same call the human's motion makes, so the tree shakes and drops its fruit. `pkp.log` notes `headbutt: the tree at (x, y, z) ...` or `headbutt: no fruit tree near ...`.

**In Link Play** (fixed in 1.7.6): only the host's game makes fruit fall, and a guest's headbutt never reached it (the other games get a player's animations, not their actions). Now the host's mod watches each transformed guest's animation: when a guest plays the headbutt stand-in, the host hits the tree for them. Tested with three players: guests' headbutts drop fruit.

**The headbutt animation** (1.7.10): instead of the stand-in (the transform's animation), a Pokémon headbutting a tree plays emote 32, "Powerful physical attack" (resident action 1016), when it has that animation; one without it keeps the stand-in. The hit still comes 0.4 s after the headbutt starts. In Link Play the host also takes that animation from a transformed guest as a headbutt, so the host and every guest need 1.7.10 (a guest playing emote 32 from the list while facing a fruit tree shakes it too). `pkp.log`: `headbutt: emote 32 (action 1016) instead of the stand-in: playing`. Tested in Link Play with two players: both see each other's headbutt, and the fruit falls.

## Residents following you (1.7.7)

As the human, D-pad Up facing a resident makes it follow you, and holding D-pad Up sends your followers back. As a Pokémon nothing happened. Both commands come from the human's beckon and stop animations (events at one of their frames), which a Pokémon doesn't have. Now:

- **tap D-pad Up** facing a resident: it follows you (the game picks the resident in front and checks how many already follow, as for the human), and your Pokémon plays a little emote;
- **hold D-pad Up** (half a second): every follower near you goes back, with another emote.

Not with ZL held (the mod's combos), with an item in hand or during a talk. In Link Play a guest's request goes to the host through the game's own message, as for a human guest. `pkp.log` notes `follow: D-pad Up: calling the resident in front ...`, `follow: a resident follows (N following now)` and `follow: D-pad Up held: followers sent back ...`.

## Emotes (1.7.7)

The game's emote wheel (D-pad Down) only has the human's emotes, which a Pokémon can't play. While you're transformed, D-pad Down opens the mod's own list instead: the residents' emotes (about 50; each Pokémon has most of them), played on your Pokémon. Up / Down move, Left / Right move by 10, A plays it and the list stays open so you can try the next, B closes. Every emote plays once: one that loops (sleeping, for example) stops when it starts over (1.7.8; it stopped after 3 seconds before), and one that reaches an animation your Pokémon doesn't have stops there instead of hiding the model (1.7.8). Emote 2 is left out of the list: it hides the model and leaves it hidden. Since 1.7.9 each entry has a name after its number, as the testers described it ("Emote 4: Sleep (no intro)", "Emote 7: Come out of Poke Ball", "Emote 8: Go into Poke Ball": your Pokémon vanishes until it comes out again); the numbers stay the same. ZL + D-pad Down is still the ability, and with an item in hand D-pad Down is the game's.

**Fixed in 1.7.8:**
- Pokémon numbered 75 and up (Cramorant, for example) had an empty list ("... has no emotes this mod knows"): the mod asked the game about the wrong animation set. It now asks with the set the game itself uses (`pkp.log`: `emote list: <Pokémon>, motion set N: M emotes`).
- D-pad Down (the list) and D-pad Up (following) took the D-pad from the game's menus too: in the bag, the main menu, crafting or a talk, Down brought up the emote message instead of moving the cursor. Both are now the mod's only out in the world, when the game's own world buttons are live (the bytes at player `+0xA9EA..0xA9EC` are 0, `+0x53A8` is not 1, and the game's own menu check `main+0xA86D5C` finds no menu: the Start menu).

On the emulator / Switch there is no list (no message box): there, picking an emote in the game's wheel while transformed plays one of the Pokémon's emotes instead.

## Elevators (1.7.19)

After riding an elevator as a Pokémon you could not talk to anyone, and an invisible floor rose under you with every jump: you were still in the ride's mode, which the human's walk-out animation ends and a Pokémon doesn't have. Now the mod puts your Pokémon in front of the doors and ends that mode, as the game does for residents. `pkp.log` notes `elevator: <Pokémon> (form N) is out`.

## Talking to Pokémon

Talking to most Pokémon makes the game turn you back into your usual character: the conversation needs it (the Pokémon that comment on your transformation don't). Since 1.2.2 the mod lets that happen and turns you back into your Pokémon when the conversation is over and you walk off.

If the game changes your form any other way, the mod turns you into your Pokémon again half a second later. If that keeps happening (more than 3 times in 20 seconds), the mod leaves it and you count as turned back: ZL + L3 transforms you again.

`pkp.log` notes each of these (`an interaction turns the player human`, `the interaction is over`, `the game turned the player into form ...`, `the game asked to turn the player into form ...`), plus `trace` lines of every form change while transformed. Please include those lines when you report a problem.

## Doors, crafting, the bag and building (1.7.0)

Since 1.7.0 a transformed player can open doors, use the crafting bench and boxes, open the bag, pick things up, and hold and place blocks, as the human does. Before, none of their prompts showed while you were transformed.

Why they were hidden: the game gives every non-human form of the player a flag (`isDitto`, player `+0x378D`) that makes it treat you as its Ditto blob and skip the human's things: the placement preview, held items, the bag and the button prompts. The mod clears that flag once you have transformed (the game sets it again on every form change, so the mod clears it each time). The setting **Use doors, the crafting bench, the bag and building while transformed** (on by default) switches this off.

Some of the human's things don't suit a Pokémon, so the mod keeps them away:

- **Chairs and beds:** the prompt still shows, but A does nothing while you're transformed. A Pokémon has no sitting or lying-down animation: in a test build, sitting down as a Pokémon locked moving, menus, moves and prompts, even after turning back, until the save was reloaded. The mod answers "no" where the game asks whether you can sit on that chair or lie on that bed (hook points `chair_use` and `bed_use`), before anything changes. Turn back with ZL + L3 to sit.
- **Items in your hand:** whatever you pick up goes into the bag as usual, but nothing is shown in your Pokémon's hand. The game puts the picked-up item on the human's hand; a Pokémon has no such hand, so the item stayed at your Pokémon's feet until you opened the bag (hook point `attach`).
- **ZR:** with the flag cleared, the game would also start the human's ZR action, which looks like an emote on a Pokémon and blocks the ability. While you're transformed the game doesn't see ZR, so it stays the ability and flying button.

`pkp.log` notes these: `interacting: <Pokémon> (form N) can use doors, the bench, the bag and build`, `no sitting for ...`, `no lying down for ...` and `nothing in hand for ...`.

**Removing accessories** (1.9.3, game 3.0.0): next to Talk, the game offers **Remove Accessories** (Y) for a resident that wears some, but only to the human. The target finder (`main+0x447504`) asks the player's virtual `0x100` ("is the player transformed") and only then whether the resident wears anything (`main+0x2E2CE0`). Hook point `undress` (`main+0x447D40`) answers "no" there for your Pokémon. The rest is a talk like any other, so you stay a Pokémon.

**Walking speed** (1.9.4): each Pokémon has its own from the game (in cm a second: Corsola runs at 70, most Pokémon at 250 to 400, the human at 350). As a Pokémon you now walk and run at 1.5 times its own speed, and sprint at 2 times (before, a Pokémon could not sprint). So a slow Pokémon stays slower than a fast one. The human, Ditto's own forms (Surf, Rollout, Glide, Magnet Rise), the residents, swimming and flying are not changed, and there is nothing to set. `pkp.log` shows the numbers: `speed: Corsola walks at 20 and runs at 70, here at 30 and 105`. A speed that another mod has changed is left alone.

**Building with an item in hand** (1.7.1): ZL + D-pad Up / Down raise and lower the block you're about to place and ZL + D-pad Left / Right rotate an object, but ZL + D-pad Down also used the ability and Left / Right picked another Pokémon. While you hold something to place (a block, furniture) the mod leaves those three to the game, transformed or not; ZR (Pokémon that can't fly) and the ability key still work. The mod tells from the player's item-in-hand state (`+0x53A8` = 2, the held item `+0x2AD8`, the placement preview `+0x36A0`).

**Building while flying** (fixed in 1.7.2): in the air, A often did nothing with the preview block showing. The game picks an animation for placing from where the block goes: beside a flying body it picks motion 740, which no Pokémon has, and the action starter (`main+0x27DA60`) refuses an action whose motion the form lacks. Blocks one layer up or down use 793 / 794, which Pokémon have, so those worked. A new hook point, `place_motion` (`main+0x27E540`, just after the motion is picked), swaps in 793 (or 794) when you place something as a Pokémon whose form lacks the motion.

**Stuck after transforming** (fixed in 1.7.2): turning into a Pokémon plays the transform action (946) for about 0.2 s. Taking off straight away, and sometimes after a game restart, it never ended, and while it plays the game refuses every new action: nothing could be placed, and opening the bag on the ground was the only thing that ended it. The mod now ends it with the game's own cancel once it has played for 1 second with your Pokémon form in place (`the transform action was still playing after 1000 ms: ended`).

**The phantom gift fruit** (fixed in 1.7.2): after showing a resident food ("look at this") as a Pokémon, the fruit stayed in your hand, invisible, with eat / put away prompts, even after turning back. The game puts the shown food away from an event in the human's animations, which a Pokémon's don't have. The mod puts it away itself once the talk has been over for half a second; a dialogue has short gaps between its lines, and putting the food away in one of those ended the dialogue early. Food you were already holding before the talk is left alone (`gift: the food shown in the talk was still in hand: put away`).

**Picking things up while flying** (1.7.12): no Pick Up prompt showed in the air, and the button did nothing. The prompt finder (`main+0x3FE150`) asks the player's "can interact now" (`main+0x2F1740`, vfunc 0x4B0) first, and that answers no while the body is in the air (bit 0 of the body flags), except for Ditto's own air forms. A new hook point, `air_act` (`main+0x2F1844`, its in-air test), lets your Pokémon through while it is flying. If the game picks a pick-up animation your Pokémon doesn't have in the air, `place_motion` swaps in the one used on the ground (745). Found with memory snapshots with and without the prompt (the player's `+0x2460`, 9 with the prompt) and a write watchpoint on it. Tested in game. One cosmetic gap: flying towards an item, the prompt may not show, but the button still picks it up (taking off beside an item keeps the prompt).

**The bag's animation** (1.7.13): opening the bag asks for motion 773, which no Pokémon has, so the form's stand-in played (Cramorant: a happy dance, which Link Play showed to the others). A new hook point, `bag_motion` (`main+0x6D0858`, the motion player's entry), plays the form's idle instead while the bag is open. Tested solo; Link Play untested.

**Quick placing and pick-ups** (1.7.13 to 1.7.16): placing plays the quick peck (motion 13) when the form has it; under water the game picked a long war cry. Pick-ups check the form's own motion records and use 745 instead of a motion only the stand-in plays. Placing or picking up while flying or swimming no longer drops or sinks you: the height is held while the action plays, emote 31's variant for the state plays (Cramorant: flying 820, swimming 818), it ends after 0.45 s, and the hover or swim comes back (1.7.14, 1.7.15). Taking off asks the game's own motion change (`main+0x6D6708`) for the hover, so the flying animation starts at once instead of after the idle ends (1.7.16). Tested in game.

**The bag while flying** (1.7.1): the game ignores every button while the player is in the air (bit 0 of the body flags), unless it is the Ditto blob, so the bag didn't open while flying. A new hook point, `air_menu` (`main+0x3164A4`, the in-air test in the player's button handler), lets your Pokémon's buttons through while it is flying. A jump in the air still ignores them, as for the human.

## Link Play

The mod changes gameplay, so every player in a Link Play session needs it.

Since 1.4.0 the other players see your Pokémon, walking and moving with its own animations, and you see theirs. Before, they saw your usual character standing still in its idle pose (only your shoes and backpack changed colour).

Why: the game does send your chosen form to the other players, but a game only changes another player's form by playing that form's transformation, and only the game's own forms (Ditto and its move forms) have one. So the Pokémon arrived and was never shown, and the movements the others received were played for a Pokémon on a human model, which stood still. Now each player's mod shows the other players' Pokémon itself, the way it shows your own: it turns their character into the Pokémon, loads that Pokémon's animations for it (a Pokémon that doesn't live in the town would be invisible otherwise) and turns them back when they do. The game's own forms, such as the Ditto blob in a small space, are still left to the game.

Tested in Link Play with 1.4.0: transforming, walking, running, jumping and flying, changing Pokémon, turning back, both players in the same Pokémon, pushing each other, abilities (the other player sees the animation and the result) and talking to Pokémon while transformed.

**Ending a session while transformed** (fixed in 1.5.0): back in your own game, the host's Pokémon looked broken until they changed Pokémon, and the guest's own character stayed broken until a restart. When a session ends the game resets the world and unloads every Pokémon's animations, but the mod still counted the ones it had loaded as loaded, so it skipped loading them again (the host). The end-of-session message also turns the guest human, and the mod then took a hold on the human animations and let it go after the reset, which took away the game's own hold on them (the guest). 1.5.0 notices the reset (a new hook point, `motion_reset`) and forgets what it had loaded, and never touches the human animations. `pkp.log` notes the reset: `the game reset every Pokemon's animations ...`.

**Picked-up items on another player's face** (fixed in 1.7.1): when another player shown as a Pokémon picked something up, your game put the item on their character's hand, which a Pokémon doesn't have, so it stuck to their face. Since 1.7.0 this was skipped only for your own character; now also for the other players shown as a Pokémon (`nothing in hand for another player's ...`). Every player needs 1.7.1 for it.

**Abilities working only once** (fixed in 1.7.0): Grow (and sometimes the others) worked once, then said "busy" until you jumped or transformed again. On a resident the game's own Pokémon code ends the Grow action; on you nothing did, so the game thought it was still playing and refused the next one. The mod now ends the action it started once the effect has happened (when you use the ability again, or 3 seconds later), with the same call the game uses when a jump interrupts an action.

**Blank eyes while swimming** (fixed in 1.7.0): as Froakie, Greninja, Cramorant and others, the eyes vanished in water. In water the game gives a player character its underwater face (face 22, made for the human and Ditto's Surf form); a Pokémon's model has no such face. The new hook point `face` (`main+0x2666C4`, just before the game sets the face) keeps the Pokémon's usual face instead, for you and for other players shown as a Pokémon.

**Crashes with three or four players** (fixed in 1.6.0): a game could crash (`pkp_crash.txt`: access violation reading `0xffffffffffffffff` in `f_71006a10e0`) right after another player changed into a Pokémon. Up to 1.5.0 the mod asked for the Pokémon form first and loaded its animations afterwards. But the game builds a model only when its animations are loaded: it threw the old model away, built nothing, and a job the game runs every frame for the four players kept using the thrown-away model until the mod built it again a few frames later. Usually that memory was still intact; when something had reused it, the game crashed. Every game sees every other player's changes, so with more players (and someone flicking through Pokémon) it became likely. Since 1.6.0 the mod loads a Pokémon's animations first and only then asks for the form, for your own character and the others', so the model is built once, with its animations. A model the game sets up by itself before they are loaded is built as the usual character for that moment instead. The animations stay loaded while the character is in that Pokémon (also while a talk turns you human) and are let go 3 seconds after it changes. The same applied to your own transformations, alone too, just far more rarely.

**Other players' emotes, follow calls, Water Gun and flying** (fixed in 1.7.9): the other players didn't see any of these animations on your Pokémon, only its walking and swimming (Link Play test of 1.7.8: the follow call, Water Gun's spray, the sleep emote and a flying Decidueye all missing; the sleeping host's eyes closed, nothing more). A game sends the others the number of the animation it plays in that character's own list, and the others play it by that same number: both games load the same list for the same Pokémon. 1.7.7 wrongly took it for the game's general animation number and changed it into that (the hook point `remote_motion`, `main+0x71B590`), so the other games looked for an animation that isn't in the list and played nothing. Flying broke the same way: in 1.4.0, before that change, the others saw your Pokémon fly. 1.7.9 passes the number on unchanged; the hook point stays, only for the log (`remote motion: player id ... record N (global G)`, once per change, for a player shown as a Pokémon). Every player needs 1.7.9 for it.

Since 1.2.2 the mod only touches your own character's controls and form. Before, a transformed player's game could also act on the other players' characters, for example by stopping them from turning back.

While a Link Play session is open, `pkp.log` also gets lines for the other players' characters: `remote player id 0x....` when one is seen, `remote trace` for each change of their form, `wants <Pokémon> (form N): loading it first`, `is <Pokémon> (form N): shown here` and `turns from <Pokémon> into form N` when the mod changes their form, and `remote model` for each model built. For every character, `loading <Pokémon> (form N)` and `<Pokémon> (form N) loaded in N ms` show the animations loading, and `... as the human until they are` a model the game set up before they were loaded. Please send every player's log with a report.

## How it works

The emulator version is an IPS patch plus a cheat file. Recompia runs the game as native code, so neither works there. This version is a Modtopia code mod (`mod.dll`):

- six of the IPS's eight code patches are `take_over` hook points at the same game instructions (`mod.toml` lists them with the instruction each one expects; the two small-space ground writers are not needed here since 1.2.2), plus two more (`to_human`, the game's "turn the player human for an interaction", and `motion_reset`, below);
- the cheat's button combos and memory writes run in the player's per-frame hook, with the player's controller read through Modtopia (`pad_read`);
- the animation loading (so non-resident Pokémon are not invisible) calls the game's own package and motion-set functions (`call_guest`), as the patch did. Since 1.6.0 it happens before the form is requested: a form's definition record is looked up the way the game's model setup does it (the definitions table's vfuncs 0x38 and 0x30), its packages (animations: the motion set's resource; model: definition `+0xC6`, which the model build `main+0x69DBE0` checks) are requested, and the motion set is acquired once they have loaded. The model setup hook builds the human instead of a form whose packages are not loaded, because the game would otherwise leave the model slot empty while the per-frame model parameter job (`main+0x6A10E0`) still reads it (the 1.5.0 Link Play crash). The mod's calls to these functions go one at a time (several players' updates run on different threads);
- world reset (1.5.0): the game's "release every motion set" (`main+0x8D12C0`, called only from its world reset `main+0xB6320`, which also runs when a Link Play session ends) is a hook point too; the mod forgets the animations it had loaded there, without releasing anything;
- Link Play (1.4.0): the same update runs for the other players' characters. Each game receives the others' wanted form (`main+0x271360` stores it), but changes their form only through a form's transformation action (`main+0x2F6FCC`), which only the game's own forms have. So the mod loads the Pokémon's animations, then requests the form on their character itself, turns them back the same way, and keeps the stand-up stretch off them in the probe hook;
- interacting (1.7.0): the player's `isDitto` byte (`+0x378D`) is cleared once the form has settled; a chair's "can this player sit" (`main+0x7C1838`) and a bed's (`main+0x79D948`) answer no for a transformed player at their entry, before they start the sit motion and set the player's activity (`[main+0x35650E8] + 0x140`, 15 for sitting, which stayed set); the player's hand-attachment manager (player `+0xFB0`, 14 slots of a fixed kind, the picked-up item is kind 7) gets nothing from `main+0x2A5D5C` while transformed;
- building and talking (1.7.2): in the action starter, a placing motion the form lacks (740) becomes 793 / 794 (`main+0x27E540`, w22 and the frame's copy); the transform action 946 left playing for 1 s is ended with `main+0x27E804`, the game's cancel; food shown in a talk (player `+0x5AF7`) is put away through the player's put-away request (`+0x5A3D`) once the talk (`[main+0x35650F8]` + slot `+0x5A39` * `0x2010`, state `+8`) has been idle 0.5 s;
- swimming (1.7.1): the drowning check (`main+0x2DD384`, each frame in water without Surf) is skipped for a Pokémon; Dive (function flag `0x94`) reads as learnt while transformed, both in the function-flag getter (`main+0x113F10`, read in about 100 places) and in "can this character dive" (`main+0x69E1E0`); diving writes the vertical speed (`E+0xBCC`) as flying does; a slow swim start (the swim idle's `0x0B` 9 transition) moves on to the fast one (`0x0B` 8) at full tilt; since 1.7.17 animation condition `0xAF` (`main+0x6F6150`, a resident-only check that calls the character's vfunc 0x1D8, a stub returning 0 for players) answers `mode == 1` for a transformed player, so swim transitions gated by it (all of Totodile's) fire;
- headbutt (1.7.1): a fruit tree's prompt starts action 917 on the player, which has no handler: the human's Headbutt motion hits through `main+0x77CAA0` (type 2) at one of its frames. For a transformed player the mod makes that call itself on the nearest fruit tree 0.4 s after the action starts;
- following and emotes (1.7.7): the follow command waits for motion kind 46 on the player (player vfunc 0x228, main+0x3FC460), which returns the byte at player `+0x59EC` when it is 1..100: a tap of D-pad Up sets it to 46 for 0.12 s; the stop is player vfunc 0x220 (`main+0x2DF220`) called with event 47. The follow manager is `[main+0x35659F8]` (a resident's leader at `+0x35F0`). The emotes are residents' actions (e.g. 882, 1022) requested on the player; the wheel's human emote (actions 500..552, started at `main+0x2DF01C`) becomes one of them at `main+0x2DF014` (`emote`). `remote_motion` (FUN `main+0x71B590`'s entry) turns the record id a game receives into that record's global motion id;
- abilities: the residents' specialty actions (Burn 700, Water 703, Bubble 705, Grow 706, Generate 709) only animate when the player asks for them, because the game applies their effect for residents only. So the mod plays the action for the animation and calls the effect itself on the cell in front of the player (found as the game finds the target of the player's own moves): Grow `main+0x1F1200`, Burn and Generate `main+0x77CEA0` (the object at the cell, as a town Pokémon), Bubble the handler of action 705, the Water Gun's hit `main+0x3694C0`.

**Game 3.0.0** (1.8.0): one library runs on both game versions. `mod.toml` lists every hook point for each version, and `src/layout.h` holds the places that differ (functions, globals, structure offsets); the mod picks the column by the game version the host reports and refuses any other. The addresses in this README are those of 2.0.1. Besides moved offsets, 3.0.0 changed the motion transitions (the command is a u16 at `+0xA`, its argument at `+0x32`, the target at `+0x12`), allows 143 entities instead of 75, and gave two functions the mod calls one more argument.

**Graphics memory** (1.9.1): textures, models and render targets share one pool (`[[[main+0x35AEBF0] + 0xF0] + 0x18] + 0x48B8`, 3.0.0: `main+0x3732800`; its free blocks are the list at `+0x30`). It is 3700 MB in 3.0.0. Recompia adds 160 bytes per pixel above 1080p, up to 4095 MB, so 4K gets about 550 MB less than it needs. When a texture does not fit, the resource manager sets bit 31 of its state (`+0x2C0`), which nothing clears: its thread runs in circles and every later load waits for ever. So the mod asks for a package only when the free blocks hold it (`mods/play-as-pokemon/graphics_memory.json`, measured per form, with the largest single piece) and 8 MB more, since the game loads residents itself. A Pokémon that lives nearby is loaded already and needs no room.

**A larger pool** (1.9.2): Recompia's limit of 4095 MB is there in case the game's allocator keeps 32-bit offsets. It does not: offsets, sizes and the pool's storage size are 64 bits from end to end. So two hooks add what was cut off, right after Recompia's own have written their sizes: `gfx_arena` (entry of `main+0x22E480`, 3.0.0: `main+0x249600`; the arena all pools come from, `[x1+0x48]`) and `gfx_pools` (entry of `main+0x1793DB0`, 3.0.0: `main+0x18DA050`; the pool, `[x1+0x98]`). They act only on exactly the sizes Recompia writes when it cut the pool off, so they do nothing at lower resolutions or once Recompia lifts its limit. The emulator build has no render resolutions and no such hooks.

**The forms of game 3.0.0** (1.9.0): `mods/play-as-pokemon/forms_3.0.0.json`. A form is a record of the character definitions (LINKDATA 1147 in 3.0.0); 25 records have a model in 3.0.0 and had none in 2.0.1, and those are all of them: 23 Pokémon, a second Alcremie record (441, the same model as 438) and a nameless one (420). The game's code puts 420 in front of the camera, so it is taken to be the new camera drone. Names come from the game's Pokémon table (LINKDATA 519: u16 form at `+6`, name at `+18`). On game 2.0.1 the mod refuses them.

A test slot in unused game memory (`main+0x3D14D00`, used by nothing in normal play) lets a script on the PC run single ability steps; it does nothing unless a script writes its marker.

The source is `src/play_as_pokemon.c`. `include/modtopia/modtopia.h` is the Modtopia SDK header (MIT, see the LICENSE beside it).

## Build

```bash
py recompia\play-as-pokemon\build.py --zig "C:\path\to\recompia\tools\build\zig\zig.exe"
```

Recompia 0.25.0 to 0.25.3 plan every mod for game 2.0.1, whatever the game files are ([Dittobyte/Recompia#1299](https://github.com/Dittobyte/Recompia/issues/1299)), so a 3.0.0 mod gets no hooks there. `--launcher-0.25` builds a package for those versions (`-game3.0.0` in its name: the 2.0.1 list holds the 3.0.0 places), which does not work on game 2.0.1. Recompia 0.25.4 fixed it, so releases use the normal package.

It writes `src/forms.h` and `mod.toml` from `mods/play-as-pokemon/pokemon.json`, `experimental.json`, `forms_3.0.0.json` and `graphics_memory.json`, compiles `mod.dll` with zig (Recompia ships one under `tools/build/zig`) and `mod.so` for Linux (with zig if it has Linux headers, else with clang + ld.lld: `--clang PATH`, e.g. llvm-mingw's), and packs `dist/recompia_play_as_pokemon-<version>.pkmod` with a `.sha256` file beside it.
