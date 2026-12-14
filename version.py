"""App version, read by the window (update check, What's New) and by PokopiaEditor.spec (exe file version).

Bump this before building a release; the GitHub release tag should be v<VERSION>.
Rewrite WHATS_NEW for each release: it is shown once, the first time that version is opened.
WHATS_NEW_PAGE is the page its button opens (None for no button)."""
VERSION = (1, 12, 0)
VERSION_STR = '.'.join(map(str, VERSION))

WHATS_NEW = [
    ('Mods for game 3.0.0', 'Play as Pokemon 1.9 and Unlimited Crafting 1.2 work on 3.0.0 and 2.0.x · '
                            'Recompia: get the .pkmod files from the release page (needs Recompia 0.25.4)'),
    ('25 new forms', 'Delibird, Swirlix, Caterpie, Doduo, Turtwig, Cresselia, Fennekin, Alcremie and more (game 3.0.0)'),
    ('Play as Pokemon on Recompia', '1.9.4: Pokémon move 1.5x as fast and can sprint (left stick click) · '
                                    'no more endless loading at 4K'),
    ('Remove Accessories', 'Works while you are a Pokémon too (game 3.0.0)'),
    ('Emulator mods', 'Play as Pokemon: fixed a start-up fault of 1.7.14 to 1.7.19 · please press Update on the Mods page'),
    ('1.11.1', 'Residents: accessory slots fit in one row (the fifth no longer covers the text below)'),
    ('Game 3.0.0', 'Saves of game 3.0.0 (Dazzling Decorations) open and save · 2.0.x saves still work'),
    ('Dazzling Decorations', 'Residents show their accessories · 25 more habitats to build · new items with icons and 3D models · '
                             'Drone camera and item-search upgrade on the Collection page'),
    ('Island Map fixes', 'Placed objects are solid in the game (you no longer walk through them; older ones are repaired) · '
                         'adding objects to an island with holes no longer crashes the game'),
    ('Paint blocks', 'Pick a colour under the block list · Repaint only: recolour blocks you already built · '
                     'Pick (I) takes the colour too'),
    ('More Island Map fixes', 'Undo and redo redraw the blocks they change · tool keys work after clicking a tool option · '
                              'painted blocks show their colour · wrong 3D models replaced'),
]
WHATS_NEW_PAGE = None
