/* Where things are in the game, per game version (1.8.0). X(name, 2.0.1, 3.0.0). Offsets of code and globals are from main.
 * 3.0.0 was lined up with 2.0.1 on 2026-12-12 with Recompia's tools/version_map (functions matched by their code, data by the code that
 * uses it), then each struct offset was read off the instructions of the matched functions. What is the same in both versions stays
 * a #define in play_as_pokemon.c.
 * On Recompia these are variables, set once by layout_set() before any hook. The Switch / emulator build makes one patch per game
 * version (PAP_GAME_300: the one for 3.0.0), so there they are constants. */
#pragma once

#define PAP_LAYOUT(X) \
    /* globals */ \
    X(PLAYER_GLOBAL,   0x3561928, 0x36E3E70)  /* [[main+this] + G_PLAYER] = the player character */ \
    X(ENTITY_TABLE,    0x356A778, 0x36EE2A8)  /* [[main+this] + 0x58] = the player's entity, + 0x58 + 8 * i the others */ \
    X(MGR_GLOBAL,      0x3561738, 0x36E3C78)  /* [main+this] + MGR_OFFSET = the animation package manager */ \
    X(MOTION_DAT,      0x35619E8, 0x36E3F30)  /* [main+this] = the motion-set table (+0x18 entries, +0x20 count, +0x22 used) */ \
    X(GAME_MGR,        0x3561710, 0x36E3C50)  /* [main+this] = the game manager */ \
    X(DB_GLOBAL,       0x35618F0, 0x36E3E38)  /* [main+this] = the game's data tables: + DB_COUNT how many, table i at +0x10 + 8 * i */ \
    X(DEF_DEFAULT,     0x35B63C0, 0x373B9BC)  /* main+this = the data of a record that has none of its own (record +8 = 0) */ \
    X(FIELD,           0x35616F8, 0x36E3C38)  /* [main+this] = the field manager; + FARM = its crops and plants */ \
    X(OBJECTS,         0x35616F0, 0x36E3C30)  /* [main+this] = the placed objects */ \
    X(NET_GLOBAL,      0x3561880, 0x36E3DC8)  /* [main+this] + 0x232: the second player's objects (no_seat) */ \
    X(WORLD,           0x34EFC98, 0x3671FD8)  /* [main+this] = the world's blocks */ \
    X(MENU_MGR_PTR,    0x3483FB8, 0x35FA898)  /* [[main+this]] = the menu manager */ \
    X(TALK_PTR,        0x35650F8, 0x36E7FF8)  /* [main+this] = the talk controller */ \
    X(FOLLOW_MGR,      0x35659F8, 0x36E88F8)  /* [main+this] = the follow manager */ \
    X(TREE_VT,         0x32669B0, 0x33D34D0)  /* a fruit tree's vtable */ \
    X(RES_MGR,         0x35AEBF0, 0x3732800)  /* [main+this] = the resource manager (see "room" in play_as_pokemon.c) */ \
    X(GFX_POOL_VT,     0x33963C8, 0x350CCF0)  /* the vtable of its graphics pools */ \
    X(SLOT,            0x3D14D00, 0x3E9DD00)  /* past the end of bss, in its last page: the test slot, and the cell passed to the game */ \
    /* functions */ \
    X(FN_MSET_ACQ,     0x8D11C0, 0x98C5C0)    /* (x0, w1 resource): acquire a motion set, binding its animations on the first use */ \
    X(FN_MSET_REL,     0x8D1380, 0x98C780)    /* (x0, w1 resource, w2 0): release it */ \
    X(FN_PKG_REQ,      0x8D20A0, 0x98D4A0)    /* (mgr, w1 package): request an animation package */ \
    X(FN_PKG_READY,    0x8D1130, 0x98C530)    /* (mgr, w1 package) -> w0 1 when loaded */ \
    X(FN_PKG_REL,      0x8D2420, 0x98D820)    /* (mgr, w1 package, w2 0): release it */ \
    X(FN_GROW,         0x1F1200, 0x207B00)    /* (farm, s16 cell[3]) -> w0 1: crops and plants in a plus shape around the cell grew a stage */ \
    X(FN_OBJECT_ACT,   0x77CEA0, 0x808540)    /* (objects, u16 *by, x, y, z, w5 0) -> bit 0: the object placed at the cell reacted */ \
    X(FN_WATER,        0x3694C0, 0x39DD20)    /* (&cell, power 1, by the player 1, 0, waterer's id, 0) -> w0 1: watered (Water Gun's) */ \
    X(FN_BUBBLE,       0x5A60E0, 0x60E400)    /* action 705's execute (handler, controller, args): the owner must be a town Pokemon */ \
    X(FN_HIT_OBJECT,   0x77CAA0, 0x8081C0)    /* (objects, w1 kind 1..0xFFF, x, y, z, by, w6 hit type) -> the object at the cell: its hit vfunc */ \
    X(FN_END_ACTION,   0x27E804, 0x2A5724)    /* (action controller, 1): the game's cancel of the action playing */ \
    X(FN_HAS_LAYER,    0x38DF8,  0x3B698)     /* (world, &u8 kind, &cell) -> 1: the cell holds a block of that kind (a query) */ \
    X(FN_PLAY_MOTION,  0x6D6708, 0x758D9C)    /* (motion part, w1 key, w2 0): the game's own motion change */ \
    X(FN_FOLLOW_EVENT, 0x2DF220, 0x30C380)    /* (player, w1 event): 47 = every follower in range goes back */ \
    X(FN_HAS_MOTION,   0x71BA40, 0x7A0260)    /* bool (u16 motion set, u32 global motion) */ \
    X(FN_SET_MODE,     0x2740A0, 0x29A8A8)    /* (character, w1 mode, x2 0, w3 0; 3.0.0: w4 1) */ \
    X(FN_PUT_AT,       0x2756E8, 0x29BF00)    /* (s0 yaw, character, x1 position, 1, 1, 1, 0, 0, 0; 3.0.0: one more, 0, on the stack) */ \
    /* managers and tables */ \
    X(G_PLAYER,        0x30,    0x38)         /* [PLAYER_GLOBAL] + this: the player, + 8 the second one (split screen) */ \
    X(MGR_OFFSET,      0x8C830, 0x8E040) \
    X(PKG_MAP,         0x4E08,  0x6458)       /* package manager + this: u16 package per resource ID */ \
    X(DB_COUNT,        0x2B70,  0x2E50) \
    X(DEF_TABLE,       0xF6,    0x111)        /* the character definitions' table number (the game takes table 0 when there are fewer) */ \
    X(ACTION_TABLE,    0x102,   0x11F)        /* the actions' table number */ \
    X(DEF_MODEL_PKG,   0xC6,    0xD4)         /* u16 the model's package: the model build builds nothing until it is loaded */ \
    X(DEF_RES,         0xD8,    0xE6)         /* u16 the animation resource (motion set) */ \
    X(DEF_RUN,         0x80,    0x8C)         /* float: the run speed, metres per second */ \
    X(DEF_WALK,        0xAC,    0xB8)         /* float: the walk speed */ \
    X(GM_PERMISSIONS,  0x8C,    0xAC)         /* game manager: the permission mask, 0 until the world is up */ \
    X(GM_ONLINE,       0x90,    0xB0)         /* u8: bit 0 a Link Play session is open, bit 1 this game hosts it, bit 2 it joined */ \
    X(GM_HANDLERS,     0xA8,    0xC8)         /* [game manager + this] + HANDLER_TABLE + 8 * id = an action handler */ \
    X(HANDLER_TABLE,   0x4470,  0x6890) \
    X(OBJ_MAP,         0x46D0,  0x4720)       /* placed objects + this: the map by cell */ \
    X(MENU_OPEN_B,     0x1240,  0x1248)       /* menu manager + this: nonzero while a menu is open (with +0x10F8) */ \
    X(TALK_SIZE,       0x2010,  0x2030)       /* talk controller: the size of a player's slot */ \
    X(ENTITIES,        0x4B,    0x8F)         /* how many entities and loaded motion sets there can be */ \
    /* player character */ \
    X(P_STATE,         0x3778, 0x3998)        /* the state machine RequestState gets (x0) */ \
    X(P_FORM_NOW,      0x5A44, 0x6874)        /* u16 current form */ \
    X(P_FORM_WANT,     0x5A46, 0x6876)        /* u16 desired form */ \
    X(P_REQ_STATE,     0x3788, 0x39A8)        /* u16 pending state */ \
    X(P_REQ_ANIM,      0x378A, 0x39AA)        /* u16 transition animation */ \
    X(P_REQ_GO,        0x378C, 0x39AC)        /* u8 request */ \
    X(P_ISDITTO,       0x378D, 0x39AD)        /* u8 set by the game for every form but the human */ \
    X(P_ACTIONS,       0x18B8, 0x19D8)        /* the player's action controller; its +0x984 = the action playing (u16) */ \
    X(P_MOTION_SET,    0x18B0, 0x19D0) \
    X(P_ID,            0x27FE, 0x2A10)        /* u16 the character's id */ \
    X(P_SPECIES,       0x398C, 0x3BFC)        /* u16 a resident's form */ \
    X(P_ATTACH,        0xFB0,  0x10D0)        /* the hand-attachment manager */ \
    X(P_HAND_MODE,     0x53A8, 0x57C8)        /* u32: 2 = item in hand, 1 = a menu */ \
    X(P_HAND_ITEM,     0x2AD8, 0x2CF8)        /* u16: item id, 0xFFFF = none */ \
    X(P_PREVIEW,       0x36A0, 0x38C0)        /* u8: placement preview shown */ \
    X(P_FIELD_BUSY,    0xA9EA, 0xB83A) \
    X(P_DROWNING,      0x5A49, 0x6879) \
    X(P_DROWN_BITS,    0x2427, 0x25CF)        /* bit 2 */ \
    X(P_WATER,         0x245E, 0x2606)        /* bit 1: the feet in water */ \
    X(P_FOOD_HELD,     0x5AF7, 0x6927)        /* u8: 1 = holding food (a gift shown) */ \
    X(P_PUT_AWAY,      0x5A3D, 0x686D)        /* u8: request: put the held item away */ \
    X(P_TALK_SLOT,     0x5A39, 0x6869)        /* u8: the player's talk slot */ \
    X(P_KIND_OVERRIDE, 0x59EC, 0x67B4)        /* u8: motion kind vfunc 0x228 (3.0.0: 0x230) returns when not 0 */ \
    X(P_WALK,          0x202C, 0x216C)        /* float: the walk speed, cm per second; + 4 the run speed (set from DEF_WALK / DEF_RUN at each form change) */ \
    X(P_MODE,          0x1EC2, 0x1FF2)        /* u8: the mode asked for (one byte before it the current one) */ \
    X(VF_REQUEST,      0x338,  0x350)         /* player vfunc: request an action */ \
    X(C_MODEL_RES,     0xE94,  0xF1C)         /* char_setup: x25 + this = where the game stores the model's animation resource */ \
    X(REG_AIR_PLAYER,  23,     21)            /* air_menu: the register that holds the player */ \
    /* player entity, motions */ \
    X(E_VY,            0xBCC, 0xBDC)          /* vertical speed, cm per frame */ \
    X(E_Y,             0xBE4, 0xBF4)          /* height (x 4 bytes before it, z 4 after) */ \
    X(INFO_KEY,        0x24,  0x28)           /* motion info: u16 the species' own index */ \
    X(INFO_GLOBAL,     0x36,  0x3A)           /* u16 the global motion id */ \
    X(INFO_VARIANT,    0x3A,  0x3E) \
    X(TR_TARGET,       0xA,   0x12)           /* motion transition: u16 the motion it leads to */ \
    X(TR_CMD,          0x22,  0xA)            /* the (first) command it waits for: a u8, in 3.0.0 a u16 */ \
    X(TR_ARG,          0x24,  0x32)           /* u8 that command's argument */

#ifdef PAP_SWITCH
#ifdef PAP_GAME_300
#define PAP_X(name, v201, v300) name = v300,
#define GAME_300 1
#else
#define PAP_X(name, v201, v300) name = v201,
#define GAME_300 0
#endif
enum { PAP_LAYOUT(PAP_X) PAP_LAYOUT_END };
#undef PAP_X
#else
#define PAP_X(name, v201, v300) static uint32_t name = v201;
PAP_LAYOUT(PAP_X)
#undef PAP_X
static int GAME_300;   /* the game is 3.0.0 */
static int layout_set(const char *game_version) {   /* 0: a game version this mod does not know */
    GAME_300 = game_version && !strcmp(game_version, "3.0.0");
    if (!GAME_300 && !(game_version && !strcmp(game_version, "2.0.1"))) return 0;
#define PAP_X(name, v201, v300) name = GAME_300 ? v300 : v201;
    PAP_LAYOUT(PAP_X)
#undef PAP_X
    return 1;
}
#endif
