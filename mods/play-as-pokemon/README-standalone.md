# Play as Pokemon

Turn into any Pokémon in Pokopia. Use their abilities: flying Pokémon can fly, and Grow, Burn, Water and Generate Pokémon can use their ability. Works in co-op / Link Play: every player needs the mod installed.

Works on **game 3.0.0** and **2.0.x (update 655360)**. The files for both are included; the right ones are used by themselves. The 3.0.0 version is not tested in an emulator yet.

## Install

- **Emulator:** unzip into your emulator's `load` folder. Then right-click Pokopia, open **Properties → Add-Ons**, and tick **Play as Pokemon**.
- **Switch with custom firmware:** unzip onto the root of the SD card (untested).

## Buttons

| Press | Does |
|---|---|
| ZL + L3 (left stick click) | Turn into the Pokémon; press again to turn back |
| ZL + D-pad Left / Right | Pick the previous / next Pokémon (A to Z). While you hold an object, they rotate it instead |
| ZR (as a flying Pokémon) | Take off. Tap to rise a little, hold to keep rising faster |
| ZL (while flying) | Go down the same way. Keep holding on the ground to land |
| ZL + ZR (while flying) | Drop out of the air |
| ZR (Pokémon that can't fly) or ZL + D-pad Down | Use the Pokémon's ability: Grow, Burn, Water or Generate, on what is in front of you. While you hold a block, ZL + D-pad Up / Down move the block instead |
| A | Open doors, use the crafting bench and boxes, open the bag and build, as your character does (also while flying or swimming), and headbutt fruit trees (the Pokémon does its "Powerful physical attack" and the fruit falls). Chairs and beds stay for your character |
| ZL (while swimming) | Dive under the surface. ZR rises again, all the way up from deep water |
| R (while swimming) | Jump, as high as on land: enough to get out of the water onto the shore. Works while swimming forward too |
| Y (facing a resident with accessories) | Remove Accessories (game 3.0.0) |
| D-pad Up (facing a resident) | Ask it to follow you. Hold D-pad Up to send your followers back |
| D-pad Down | The game's emote wheel: while you're a Pokémon, an emote you pick plays one of the Pokémon's own emotes |

Tilt the left stick all the way to fly or swim fast at once.

Talking to a Pokémon turns you back into your character for the conversation; walk off afterwards and you turn back into your Pokémon. In Link Play everyone needs the mod, and then the others see your Pokémon (with its animations) and you see theirs.

## Change the Pokémon

While playing, ZL + D-pad Left / Right go through every Pokémon from A to Z. If you are already transformed, you change as soon as you stop.

You start as **Ditto**. To start as a different Pokémon:

1. Open the file for your game in Notepad: `24B7F2793553D9D2.txt` for game 3.0.0, `76A489F3BD3642FA.txt` for 2.0.x. It is in the `cheats` folder you unzipped.
2. Near the top, find the line that starts with `020F0000`. On game 3.0.0 it is:

   ```
   020F0000 03E9DC06 00000046
   ```

3. Change **only the last 8 characters**, `00000046`, to the code of your Pokémon from the list below.
   For example, for Pikachu the line becomes:

   ```
   020F0000 03E9DC06 00000002
   ```

4. Save the file and restart the game.

`00000046` is Ditto, so change it back to that to go back to Ditto.

## Pokémon codes

Press **Ctrl+F** to search for a Pokémon. Those marked * are new in game 3.0.0 and only work there.

| Pokémon             | Code     |
|---------------------|----------|
| Abra                | 00000034 |
| Absol               | 00000138 |
| Aerodactyl          | 0000007A |
| Alakazam            | 0000000F |
| Alcremie *          | 000001B6 |
| Alomomola           | 00000181 |
| Altaria             | 00000137 |
| Amaura              | 00000121 |
| Ampharos            | 000000D9 |
| Appletun            | 0000018E |
| Applin              | 0000018C |
| Arbok               | 0000002C |
| Arcanine            | 00000007 |
| Ariados             | 00000080 |
| Armarouge           | 00000126 |
| Articuno            | 0000004A |
| Audino              | 00000101 |
| Aurorus             | 00000122 |
| Axew                | 00000139 |
| Azumarill           | 000000DB |
| Azurill             | 000000E4 |
| Barboach            | 00000169 |
| Bastiodon           | 000000F6 |
| Beldum              | 000000EF |
| Bellossom           | 00000081 |
| Bellsprout          | 00000038 |
| Blastoise           | 0000002B |
| Blaziken            | 000000E3 |
| Blissey             | 00000057 |
| Bonsly              | 0000012C |
| Braixen *           | 000001B3 |
| Brionne             | 0000015A |
| Bruxish             | 00000188 |
| Buizel              | 0000017D |
| Bulbasaur           | 0000001B |
| Butterfree *        | 000001A7 |
| Cacnea              | 000000ED |
| Cacturne            | 000000EE |
| Carkol              | 0000012F |
| Carvanha            | 0000016C |
| Caterpie *          | 000001A5 |
| Ceruledge           | 00000127 |
| Chandelure          | 0000008A |
| Chansey             | 00000042 |
| Charcadet           | 00000125 |
| Charizard           | 00000003 |
| Charjabug           | 0000008F |
| Charmander          | 00000028 |
| Charmeleon          | 00000029 |
| Chatot              | 000000FD |
| Chef Dente          | 000000CD |
| Chewtle             | 0000018A |
| Chinchou            | 00000166 |
| Cinccino            | 00000103 |
| Cinderace           | 0000009F |
| Clefable            | 000000A4 |
| Clefairy            | 000000A3 |
| Cleffa              | 000000AA |
| Clodsire            | 00000108 |
| Cloyster            | 00000162 |
| Coalossal           | 00000130 |
| Combee              | 000000F7 |
| Combusken           | 000000E2 |
| Conkeldurr          | 00000064 |
| Corphish            | 0000015C |
| Corsola             | 00000173 |
| Corviknight         | 0000006B |
| Corvisquire         | 0000006A |
| Cramorant           | 00000124 |
| Cranidos            | 000000F3 |
| Crawdaunt           | 0000015D |
| Cresselia *         | 000001AF |
| Crobat              | 000000D6 |
| Croconaw            | 00000164 |
| Cubone              | 00000129 |
| Cyndaquil           | 00000112 |
| Dachsbun            | 00000132 |
| Dartrix             | 00000067 |
| Decidueye           | 00000068 |
| Dedenne             | 00000123 |
| Delcatty *          | 000001AB |
| Delibird *          | 000000CF |
| Delphox *           | 000001B4 |
| Dhelmise            | 00000189 |
| Diglett             | 0000000D |
| Dipplin             | 00000192 |
| Ditto               | 00000046 |
| DJ Rotom            | 00000133 |
| Dodrio *            | 000001B8 |
| Doduo *             | 000001B7 |
| Dragapult           | 000000BD |
| Dragonair           | 0000007C |
| Dragonite           | 0000007D |
| Drakloak            | 000000BC |
| Dratini             | 0000007B |
| Drednaw             | 0000018B |
| Dreepy              | 000000BB |
| Drifblim            | 000000B2 |
| Drifloon            | 000000B1 |
| Drilbur             | 000000B6 |
| Dugtrio             | 00000031 |
| Dusclops            | 0000011B |
| Dusknoir            | 0000011E |
| Duskull             | 0000011A |
| Eevee               | 00000018 |
| Ekans               | 00000020 |
| Electabuzz          | 00000043 |
| Electivire          | 0000005E |
| Electrode           | 00000098 |
| Elekid              | 00000055 |
| Empoleon            | 00000074 |
| Entei               | 000000AC |
| Espeon              | 00000050 |
| Excadrill           | 000000B7 |
| Exeggcute           | 00000022 |
| Exeggutor           | 00000041 |
| Farfetch’d          | 00000134 |
| Farigiraf           | 00000142 |
| Feebas              | 0000016A |
| Fennekin *          | 000001B2 |
| Feraligatr          | 00000165 |
| Fidough             | 00000131 |
| Finneon             | 0000017F |
| Flaaffy             | 000000D8 |
| Flapple             | 0000018D |
| Flareon             | 00000049 |
| Floatzel            | 0000017E |
| Floragato           | 000000BF |
| Flygon              | 000000EC |
| Fraxure             | 0000013A |
| Frillish            | 00000174 |
| Frillish (2)        | 00000172 |
| Froakie             | 0000006C |
| Frogadier           | 0000006D |
| Gallade             | 000000B5 |
| Garbodor            | 00000087 |
| Gardevoir           | 0000009C |
| Gastly              | 00000008 |
| Gastrodon           | 000000FB |
| Gastrodon (2)       | 000000FC |
| Gengar              | 00000040 |
| Geodude             | 00000012 |
| Gholdengo           | 0000010A |
| Gimmighoul          | 00000109 |
| Girafarig           | 00000135 |
| Glaceon             | 00000061 |
| Glimmet             | 00000140 |
| Glimmora            | 00000141 |
| Gloom               | 00000077 |
| Golbat              | 000000A8 |
| Golduck             | 00000032 |
| Golem               | 0000003B |
| Golisopod           | 00000187 |
| Goodra              | 0000008D |
| Goomy               | 0000008B |
| Gourgeist           | 00000161 |
| Granbull *          | 000001A9 |
| Graveler            | 0000003A |
| Greninja            | 0000006E |
| Grimer              | 00000014 |
| Grotle *            | 000001AD |
| Growlithe           | 00000033 |
| Grubbin             | 0000008E |
| Gulpin              | 00000082 |
| Gurdurr             | 00000063 |
| Gyarados            | 00000079 |
| Happiny             | 00000059 |
| Hariyama            | 00000119 |
| Haunter             | 0000003F |
| Haxorus             | 0000013B |
| Heracross           | 000000DE |
| Hitmonchan          | 000000D2 |
| Hitmonlee           | 000000D1 |
| Hitmontop           | 000000E0 |
| Ho-Oh               | 00000058 |
| Honchkrow           | 000000B3 |
| Hoothoot            | 0000007E |
| Hoppip              | 00000148 |
| Horsea              | 00000155 |
| Hydrapple           | 00000193 |
| Igglybuff           | 0000004F |
| Illumise            | 000000E9 |
| Inkay               | 00000184 |
| Ivysaur             | 00000026 |
| Jellicent           | 00000175 |
| Jellicent (2)       | 00000176 |
| Jigglypuff          | 0000000B |
| Jirachi             | 0000014E |
| Jolteon             | 00000048 |
| Jumpluff            | 0000014A |
| Kadabra             | 00000035 |
| Kilowattrel         | 0000014C |
| Kingdra             | 00000168 |
| Kirlia              | 0000009B |
| Koffing             | 000000D3 |
| Kricketot           | 00000084 |
| Kricketune          | 00000085 |
| Kyogre              | 000000F2 |
| Lampent             | 00000089 |
| Lanturn             | 00000167 |
| Lapras              | 0000001C |
| Larvesta            | 0000013C |
| Larvitar            | 000000C5 |
| Leafeon             | 00000060 |
| Lilligant *         | 000001B1 |
| Litwick             | 00000088 |
| Lombre              | 000000A1 |
| Lotad               | 000000A0 |
| Lucario             | 0000005C |
| Ludicolo            | 000000A2 |
| Lugia               | 000000AE |
| Lumineon            | 00000180 |
| Luvdisc             | 0000017C |
| Machamp             | 00000037 |
| Machoke             | 00000036 |
| Machop              | 00000009 |
| Magby               | 00000056 |
| Magikarp            | 00000023 |
| Magmar              | 00000044 |
| Magmortar           | 0000005F |
| Magnemite           | 00000013 |
| Magneton            | 0000003D |
| Magnezone           | 0000005D |
| Makuhita            | 00000118 |
| Malamar             | 00000185 |
| Manaphy             | 0000015F |
| Mareanie            | 0000016E |
| Mareep              | 000000D7 |
| Marill              | 000000DA |
| Marowak             | 0000012A |
| Marshtomp           | 0000017A |
| Mawile              | 000000E5 |
| Meowscarada         | 000000C0 |
| Meowth              | 00000070 |
| Metagross           | 000000F1 |
| Metang              | 000000F0 |
| Metapod *           | 000001A6 |
| Mew                 | 0000004D |
| Mewtwo              | 0000004C |
| Milcery *           | 000001B5 |
| Milotic             | 0000016B |
| Mime Jr.            | 000000B4 |
| Mimikyu             | 00000091 |
| Minccino            | 00000102 |
| Minun               | 000000E7 |
| Misdreavus          | 000000DD |
| Mismagius           | 0000011C |
| Moltres             | 00000024 |
| Mosslax             | 0000010B |
| Mr. Mime            | 000000A9 |
| Mudkip              | 00000179 |
| Muk                 | 0000003E |
| Munchlax            | 0000005A |
| Murkrow             | 000000C4 |
| Ninetales           | 000000A6 |
| Noctowl             | 0000007F |
| Noibat              | 0000013E |
| Noivern             | 0000013F |
| Oddish              | 00000076 |
| Onix                | 00000006 |
| Paras               | 00000005 |
| Parasect            | 0000002F |
| Pawmi               | 00000095 |
| Pawmo               | 00000096 |
| Pawmot              | 00000097 |
| Peakychu            | 00000075 |
| Pelipper            | 00000117 |
| Persian             | 00000071 |
| Petilil *           | 000001B0 |
| Phione              | 0000015E |
| Pichu               | 0000004E |
| Pidgeot             | 00000110 |
| Pidgeotto           | 0000010F |
| Pidgey              | 0000010E |
| Pikachu             | 00000002 |
| Pincurchin          | 0000018F |
| Pinsir              | 000000D5 |
| Piplup              | 00000072 |
| Plusle              | 000000E6 |
| Politoed            | 000000CB |
| Poliwag             | 000000C8 |
| Poliwhirl           | 000000C9 |
| Poliwrath           | 000000CA |
| Popplio             | 00000156 |
| Porygon             | 00000111 |
| Porygon-Z           | 0000011D |
| Porygon2            | 00000115 |
| Primarina           | 0000015B |
| Prinplup            | 00000073 |
| Professor Tangrowth | 00000025 |
| Psyduck             | 0000000E |
| Pumpkaboo           | 00000160 |
| Pupitar             | 000000C6 |
| Quilava             | 00000113 |
| Raboot              | 0000009E |
| Raichu              | 0000002D |
| Raikou              | 000000AB |
| Ralts               | 0000009A |
| Rampardos           | 000000F4 |
| Riolu               | 0000005B |
| Rolycoly            | 0000012E |
| Rookidee            | 00000069 |
| Rowlet              | 00000066 |
| Sableye             | 000000AF |
| Scizor              | 00000054 |
| Scorbunny           | 0000009D |
| Scyther             | 00000016 |
| Seadra              | 00000163 |
| Serperior           | 00000100 |
| Servine             | 000000FF |
| Sharpedo            | 0000016D |
| Shellder            | 00000159 |
| Shellos             | 000000F9 |
| Shellos (2)         | 000000FA |
| Shieldon            | 000000F5 |
| Skiploom            | 00000149 |
| Skitty *            | 000001AA |
| Skwovet             | 00000092 |
| Sliggoo             | 0000008C |
| Slowbro             | 0000003C |
| Slowking            | 00000052 |
| Slowpoke            | 0000001E |
| Slurpuff *          | 00000183 |
| Smearguru           | 000000C3 |
| Snivy               | 000000FE |
| Snorlax             | 0000001A |
| Snubbull *          | 000001A8 |
| Spinarak            | 0000006F |
| Sprigatito          | 000000BE |
| Squirtle            | 00000004 |
| Starmie             | 00000178 |
| Staryu              | 00000177 |
| Steelix             | 00000053 |
| Stunfisk            | 00000170 |
| Sudowoodo           | 0000012B |
| Suicune             | 000000AD |
| Swablu              | 00000136 |
| Swalot              | 00000083 |
| Swampert            | 0000017B |
| Swirlix *           | 00000182 |
| Sylveon             | 00000065 |
| Tangela             | 00000015 |
| Tangrowth           | 0000001D |
| Tatsugiri           | 00000105 |
| Tatsugiri (2)       | 00000106 |
| Tatsugiri (3)       | 00000107 |
| Timburr             | 00000062 |
| Tinkatink           | 000000C1 |
| Tinkaton            | 0000014D |
| Tinkatuff           | 000000C2 |
| Tinkmaster          | 000000CC |
| Torchic             | 000000E1 |
| Torkoal             | 000000B0 |
| Torterra *          | 000001AE |
| Totodile            | 00000157 |
| Toxapex             | 0000016F |
| Toxel               | 00000093 |
| Toxtricity          | 00000094 |
| Toxtricity (2)      | 00000104 |
| Trapinch            | 000000EA |
| Trubbish            | 00000086 |
| Turtwig *           | 000001AC |
| Typhlosion          | 00000114 |
| Tyranitar           | 000000C7 |
| Tyrantrum           | 00000120 |
| Tyrogue             | 000000DF |
| Tyrunt              | 0000011F |
| Umbreon             | 00000051 |
| Vaporeon            | 00000047 |
| Veluza              | 00000171 |
| Venomoth            | 0000000C |
| Venonat             | 00000030 |
| Venusaur            | 00000027 |
| Vespiquen           | 000000F8 |
| Vibrava             | 000000EB |
| Victreebel          | 00000011 |
| Vikavolt            | 00000090 |
| Vileplume           | 00000078 |
| Volbeat             | 000000E8 |
| Volcanion           | 0000012D |
| Volcarona           | 0000013D |
| Voltorb             | 00000021 |
| Vulpix              | 000000A5 |
| Wartortle           | 0000002A |
| Wattrel             | 0000014B |
| Weepinbell          | 00000039 |
| Weezing             | 000000D4 |
| Whiscash            | 00000158 |
| Wigglytuff          | 0000002E |
| Wiglett             | 00000190 |
| Wimpod              | 00000186 |
| Wingull             | 00000116 |
| Wooper              | 000000DC |
| Wugtrio             | 00000191 |
| Zapdos              | 0000004B |
| Zoroark             | 000000B9 |
| Zorua               | 000000B8 |
| Zubat               | 000000A7 |

## Experimental forms

These are not Pokémon: story objects and the shapes Ditto takes for its moves. They use the same line in the cheat file. The two towers are very large.

| Form                                  | Code     |
|---------------------------------------|----------|
| Alcremie (alternate) *                | 000001B9 |
| Barrel with bottle                    | 0000010C |
| Camera drone *                        | 000001A4 |
| Ditto (Glide form)                    | 00000099 |
| Ditto (human form, underwater sounds) | 000000D0 |
| Ditto (Magnet Rise form)              | 00000128 |
| Ditto (Rollout form)                  | 000000CE |
| Ditto (Surf form)                     | 0000001F |
| Ditto flag                            | 00000147 |
| Master Ball                           | 00000144 |
| Mewtwo (alternate)                    | 00000146 |
| Sand-covered tower (huge)             | 00000145 |
| Team Rocket tower (huge)              | 00000143 |
