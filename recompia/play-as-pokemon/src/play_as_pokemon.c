/* Play as Pokemon for Recompia (Modtopia code mod). GPL-3.0-or-later.
 *
 * The same mod as the emulator version (mods/play-as-pokemon: an IPS patch plus a cheat file), rebuilt on Modtopia:
 * every code patch of the IPS is a take_over hook point here (mod.toml), and the cheat's button combos and memory writes
 * run in the player's per-frame hook with the player's pad (pad_read). Since 1.8.0 one library runs on game 2.0.1 (main build
 * 76a489f3bd3642fa, the one the emulator version targets) and 3.0.0 (24b7f2793553d9d2): layout.h has the places that differ. The
 * addresses and offsets in the comments below are 2.0.1's.
 *
 * The state the IPS kept in the game's memory (main+0x3D14C00..) lives in this library instead:
 *   g_form       the form the player is turned into (a character-definition ID, 0 = not transformed)
 *   g_holds      the animation packages and motion sets this mod holds for the player's forms (1.6, see "holds")
 *   g_load       the form whose animations are loading: it is requested once they are (1.6)
 *
 * Hook points (see mod.toml and re/build/build_v06.py / build_v07.py for the original patches):
 *   form_get       desired-form getter: returns g_form while transformed
 *   form_set       desired-form setter: stores g_form while transformed
 *   request_state  RequestState: drops the request for state 1 (human) while transformed
 *   probe          animation condition 0x56 (wall probe): true for the player while transformed (no stretch / flashing)
 *   swim_cond      animation condition 0xAF (a resident's, always false for a player): as for a resident while transformed (1.7.17:
 *                  Totodile's ways into its swim)
 *   to_human       the game's "turn the player human for an interaction" (talking): noted, the player turns back after it
 *   char_setup     the character's model setup: a player's model in one of this mod's forms is built only once the form's
 *                  animations are loaded (1.6), else as the human for the moment
 *   player_tick    the player's update: buttons, loading a form's animations before asking for it, flying, the Pokemon's
 *                  ability (Grow, Burn, Water), and turning the player back into the Pokemon when the game changed the form
 *                  some other way (talking to a Pokemon)
 *   motion_reset   the world reset's "release every motion set" (1.5): the mod forgets the animations it had loaded
 *
 * Every hook acts on the player's own character only. In Link Play the other players are characters of the same kind, and
 * RequestState runs for every character, so without that check a transformed player's game would also keep the others from
 * turning back and hand them its own form.
 *
 * Link Play (1.4): the game sends each player's wanted form to the others, but a game only turns another player into the
 * game's own six player forms (it plays that form's transformation action). So player_tick, char_setup and probe also act on
 * the other players' characters while they are in one of this mod's forms: see "Link Play" below.
 */
#include <modtopia/modtopia.h>

#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#ifdef _WIN32
#include <windows.h>
#elif !defined(PAP_SWITCH)
#include <time.h>
#endif

#include "forms.h"
#include "layout.h"

MT_DECLARE_MOD()

/* The Switch / emulator build fills two unused game functions; the first is full, so these helpers go to the second
   (build_emulator.py places .text2.* there). Nothing on Recompia. */
#ifdef PAP_SWITCH
#define CAVE2_FN __attribute__((section(".text2.moved"), noinline))
#define CAVE3_FN CAVE2_FN   /* up to 1.7.19 in a third place, which the game runs at start-up (a static initialiser): not any more */
#else
#define CAVE2_FN
#define CAVE3_FN
#endif

/* ---------------------------------------------------------------- game offsets (main-relative, 2.0.1) */

/* player character */
#define TRANSFORM_ANIM 0x3B2
#define HUMAN 1
#define HUMAN_RES 1    /* the human model's animation resource: the game's own, never loaded or released by the mod */
#define FORM_MAX 1000  /* the player update applies a pending state 1..1000 */

/* character definitions (1.6): the record of a form, as the model setup (main+0x27CAD0) and main+0x276764 find it */
#define PKG_MAX       0x3FF          /* package ids 1..0x3FF */

/* player entity (flying) */
#define E_MOTION 0x228   /* current motion record */
#define E_MSET   0x260   /* motion set: +0xC8 records, +0xD0 count */
#define MOTION_IDLE  1
#define MOTION_HOVER 7
#define INFO_FLYING  0x22

/* abilities (1.3) */
#define FARM          0x11058ull
#define A_CURRENT     0x984
#define VF_POSITION   0x140          /* player vfuncs: position (q0 = x, y, z), yaw (s0, radians), request an action */
#define VF_YAW        0x18
#define ACT_BURN      700            /* the residents' specialty actions: on the player they play the animation only */
#define ACT_WATER     703
#define ACT_GROW      706
#define BURN_HANDLER  120            /* the Burn action's handler: what a resident's Burn passes as w5 (object vfunc 0x118) */
#define POWER_HANDLER 122            /* Generate's (action 709): w5 'z' = object vfunc 0x120, a light or machine is powered */
#define BUBBLE_HANDLER 121           /* action 705's handler: Water's Bubble, 13 cells around the target (sludge, crops) */
#define ACT_GENERATE  709
#define ACT_BUBBLE    705            /* a resident's Bubble: the animation for it */
#define ACT_HEADBUTT  917            /* a fruit tree's "Headbutt" prompt asks the player for it (tree vfunc 0x28, message 0x400) */
#define ACT_PLACE        1
#define ACT_PICK_UP      877   /* 1.7.12: picking up an item (motion 745 on the ground) */
#define ACT_TRANSFORM 946            /* a form change (in a Pokemon form it plays the form's stand-in motion: Cramorant 242) */
#define A_MOTION      0x9DA          /* action controller: the motion its last action started (u16, main+0x27DA60) */
#define HIT_HEADBUTT  2
#define ACT_HUMAN_ZR  881           /* what the game starts on ZR when isDitto is 0 (an emote-like motion on a Pokemon): see "interacting" */
#define SLUDGE        8              /* the block kind Bubble works on (the sludge on Bleak Beach) */
#define RESIDENT_IDS  0x2            /* a character id's top nibble: 1 players, 2 the town's Pokemon */
#define PLAYER_IDS    0x1
#define SLOT_MAGIC    0x42414B50u    /* "PKAB" */

/* ---------------------------------------------------------------- state */
static const MtHost *H;
static MtMod *M;
static uint64_t MAIN;

#ifdef PAP_SWITCH
/* The Switch / emulator build (mods/play-as-pokemon/src/build_emulator.py) keeps these two where the Pokopia Editor's live controls
   and the Pokemon-choice cheat find them: u16 main+0x3D14C00 the form held, u16 main+0x3D14C06 the chosen Pokemon (0: the default). */
extern _Atomic uint16_t pap_form, pap_selected;
#define g_form pap_form
#define g_selected pap_selected
#else
static _Atomic uint16_t g_form;        /* read by hooks on any game thread */
#endif
static uint16_t g_load;                /* the player's own thread only (update, model setup): the form waiting for its animations */
static uint64_t g_load_since;
#ifndef PAP_SWITCH
static _Atomic uint16_t g_selected = DEFAULT_FORM;   /* what the combo turns the player into */
#endif
static _Atomic int g_settings_changed;
static _Atomic int g_fly = 1, g_cycle = 1, g_messages = 1;
static _Atomic int g_fly_top = 400;   /* the top climbing / descending speed, cm per second (setting fly_speed) */
enum { AB_GROW, AB_BURN, AB_WATER, AB_GENERATE, AB_KINDS };
#ifndef PAP_SWITCH
static const char *const AB_NAMES[] = {"Grow", "Burn", "Water", "Generate"};
#endif
static _Atomic int g_abilities = 1, g_ability = -1;   /* -1: the Pokemon's own (ABILITY_OF) */
static _Atomic int g_interact = 1;   /* doors, the crafting bench, the bag and building while transformed (1.7) */
static uint32_t g_prev_buttons;
static int g_prev_key_on, g_prev_key_off, g_prev_key_ability;
#ifndef PAP_SWITCH
static int g_prev_key_toggle;
#endif
enum { PRESS_NONE, PRESS_ZR, PRESS_COMBO, PRESS_KEY };
static int g_ab_press;   /* the ability button pressed this frame (buttons), used by abilities() */
/* Everything timed is in milliseconds, never in frames: Recompia's frame rate is whatever the player set (60, 120, unlimited). */
#define REQUEST_GAP_MS   700   /* least time between two form requests */
#define SETTLED_MS       250   /* how long the last form change must have been complete */
#define REQUEST_MAX_MS  3000   /* a form change that never settles does not block the next one for longer */
#define CYCLE_PAUSE_MS   350   /* ZL + D-pad Left / Right: transform once the player stops flicking through the list */
#define DROP_HOLD_MS     120   /* ZL + ZR held this long = drop (a shorter overlap is a change of direction) */
#define LAND_STILL_MS     70   /* descending without losing height for this long = standing on something */
#define HOP_MS            50   /* the landing hop */
#define REVERT_WAIT_MS   500   /* the game changed the form: let its own change finish this long before turning back */
#define REVERT_LIMIT       3   /* turn back at most this often within REVERT_WINDOW_MS, then leave the form as the game wants it */
#define REVERT_WINDOW_MS 20000
#define INTERACTION_QUIET_MS 1000   /* an interaction is over once the game stopped asking for the human form this long ... */
#define WALK_MS           250   /* ... and the player has walked (left stick past WALK_STICK) this long */
#define WALK_STICK      12000
static _Atomic uint64_t g_interaction_at;   /* the game's last "turn the player human for an interaction" while transformed (0 = none) */
static uint64_t g_interaction_start, g_walk_since;
static int16_t g_lx, g_ly;                  /* the left stick, as buttons() last read it */
static int g_want = -1;                 /* the form to turn into once the last change is done (0 = human, -1 = nothing waiting) */
static uint64_t g_want_after;           /* not before this time */
static uint64_t g_last_request, g_settled_since;
static int g_zr_was, g_takeoff, g_descending;
static uint64_t g_both_since, g_still_since, g_hop_until;
static float g_ref_y;
static uint64_t g_wrong_since, g_revert_window;   /* keep_form */
static int g_reverts;

static uint64_t now_us(void) {
#ifdef _WIN32
    static LARGE_INTEGER f;
    LARGE_INTEGER c;
    if (!f.QuadPart) QueryPerformanceFrequency(&f);
    QueryPerformanceCounter(&c);
    return (uint64_t)(c.QuadPart / f.QuadPart) * 1000000 + (uint64_t)(c.QuadPart % f.QuadPart) * 1000000 / (uint64_t)f.QuadPart + 1;
#elif defined(PAP_SWITCH)
    uint64_t c, f;
    __asm__ volatile("mrs %0, cntpct_el0" : "=r"(c));
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(f));
    if (!f) f = 19200000;
    return c / f * 1000000 + c % f * 1000000 / f + 1;
#else
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000 + (uint64_t)t.tv_nsec / 1000 + 1;
#endif
}
static uint64_t now_ms(void) { return now_us() / 1000 + 1; }

/* ---------------------------------------------------------------- guest memory */
static int rd(uint64_t a, void *out, size_t n) { return a && H->mem_read(a, out, n) == MT_OK; }
static uint64_t r64(uint64_t a) { uint64_t v = 0; return rd(a, &v, 8) ? v : 0; }
static int r16(uint64_t a, uint16_t *v) { return rd(a, v, 2); }
static void w8(uint64_t a, uint8_t v) { H->mem_write(a, &v, 1); }
static void w16(uint64_t a, uint16_t v) { H->mem_write(a, &v, 2); }
static void w64(uint64_t a, uint64_t v) { H->mem_write(a, &v, 8); }
static void wf(uint64_t a, float v) { H->mem_write(a, &v, 4); }

static uint64_t player(void) {
    uint64_t g = r64(MAIN + PLAYER_GLOBAL);
    return g ? r64(g + G_PLAYER) : 0;
}
/* 1 when a hooked function is working on the player's own character (x0 = the character) */
static int is_player(uint64_t obj) {
    uint64_t P = player();
    return P && obj == P;
}
static uint64_t pkg_mgr(void) {
    uint64_t g = r64(MAIN + MGR_GLOBAL);
    return g ? g + MGR_OFFSET : 0;
}
static uint16_t pkg_of(uint64_t mgr, uint16_t res) {
    uint16_t p = 0;
    r16(mgr + PKG_MAP + (uint64_t)res * 2, &p);
    return p;
}
static uint64_t call(uint64_t fn, uint64_t x0, uint64_t x1, uint64_t x2) {
    MtCall c;
    memset(&c, 0, sizeof c);
    c.x[0] = x0, c.x[1] = x1, c.x[2] = x2;
    if (H->call_guest(MAIN + fn, &c) != MT_OK) return 0;
    return c.x[0];
}
static uint64_t call_at(uint64_t addr, uint64_t x0, uint64_t x1) {   /* a guest function by its address (a vfunc) */
    MtCall c;
    memset(&c, 0, sizeof c);
    c.x[0] = x0, c.x[1] = x1;
    if (!addr || H->call_guest(addr, &c) != MT_OK) return 0;
    return c.x[0];
}
static uint64_t vfunc(uint64_t obj, uint32_t off) {
    uint64_t vt = r64(obj);
    return vt ? r64(vt + off) : 0;
}
/* The game's animation package and motion set functions keep plain counts. The mod calls them from several game threads at once
   (each player's update and model setup can run on its own worker), so its calls go one at a time. */
static atomic_flag g_game_lock = ATOMIC_FLAG_INIT;
static void spin_pause(void) {
#if defined(__x86_64__) || defined(__i386__)
    __builtin_ia32_pause();
#elif defined(__aarch64__)
    __asm__ volatile("yield");
#endif
}
static uint64_t game_call(uint64_t fn, uint64_t x0, uint64_t x1, uint64_t x2) {
    while (atomic_flag_test_and_set_explicit(&g_game_lock, memory_order_acquire)) spin_pause();
    uint64_t r = call(fn, x0, x1, x2);
    atomic_flag_clear_explicit(&g_game_lock, memory_order_release);
    return r;
}
/* The motion set of a resource as FN_MSET_ACQ finds it (0 when it has none). */
static uint64_t motion_set(uint16_t res) {
    uint64_t dat = r64(MAIN + MOTION_DAT);
    uint16_t n = 0, used = 0;
    if (!dat || !r16(dat + 0x20, &n) || !r16(dat + 0x22, &used) || !n || !used) return 0;
    uint64_t table = r64(dat + 0x18);
    for (uint32_t i = 0, seen = 0; i < n && seen < used; i++) {
        uint64_t e = r64(table + 8ull * i);
        int32_t id = 0;
        if (!e || !rd(e + 8, &id, 4) || id < 0) continue;
        if (id == res) return r64(e);
        seen++;
    }
    return 0;
}
static int motion_set_uses(uint64_t set) {   /* -1: no set, or not loaded (FN_MSET_ACQ / REL then do nothing) */
    uint8_t loaded = 0;
    uint16_t count = 0;
    if (!set || !rd(set + 0x1076, &loaded, 1) || !loaded || !r16(set + 0x1074, &count)) return -1;
    return count;
}

/* A form's definition record, found as the game's model setup finds it: vfunc 0x38(0) of the definitions table, then its
   vfunc 0x30(form). 0 when the tables are not up. */
static uint64_t def_record(uint16_t form) {
    uint64_t db = r64(MAIN + DB_GLOBAL), tbl, sub;
    uint32_t n = 0;
    if ((uint16_t)(form - 1) >= FORM_MAX || !db || !rd(db + DB_COUNT, &n, 4)) return 0;
    tbl = r64(db + (n <= DEF_TABLE ? 0 : 8ull * DEF_TABLE) + 0x10);
    sub = tbl ? call_at(vfunc(tbl, 0x38), tbl, 0) : 0;
    return sub ? call_at(vfunc(sub, 0x30), sub, form) : 0;
}
static uint64_t def_data(uint64_t rec) {
    uint64_t d = r64(rec + 8);
    return d ? d : MAIN + DEF_DEFAULT;
}

/* ---------------------------------------------------------------- forms */
#ifndef PAP_SWITCH   /* names: for the log, the messages and the menu, which a Switch does not have */
static const char *form_name(uint16_t id) {
    for (int i = 0; i < FORM_COUNT; i++)
        if (FORMS[i].id == id) return FORMS[i].name;
    return "?";
}
static int form_by_name(const char *name) {
    for (int i = 0; name && i < FORM_COUNT; i++)
        if (!strcmp(FORMS[i].name, name)) return FORMS[i].id;
    return -1;
}
#endif
#ifdef PAP_SWITCH
#define say(fmt, a) ((void)0)   /* no message box */
#else
static void say_for(double seconds, const char *fmt, const char *a) {
    if (!atomic_load(&g_messages) || !MT_HOST_HAS(H, notify) || !H->notify) return;
    char t[200];
    snprintf(t, sizeof t, fmt, a);
    H->notify(M, t, seconds);
}
static void say(const char *fmt, const char *a) { say_for(2.5, fmt, a); }
/* How to transform and turn back: ZL + L3, and the toggle key if one is set (F4 by default, 1.7.18) */
static const char *turn_keys(void) {
    static char b[48];
    const char *k = H->config_string(M, "key_toggle");
    if (k && *k) snprintf(b, sizeof b, "ZL + L3 or %s", k);
    else snprintf(b, sizeof b, "ZL + L3");
    return b;
}
#endif

/* The Pokemon the combo turns the player into (on a Switch the choice cheat may not have set one yet). */
static uint16_t selected(void) {
    uint16_t f = atomic_load(&g_selected);
    return f ? f : DEFAULT_FORM;
}

/* The game's own player forms: human, Ditto, and the move forms. The game keeps their animations loaded and changes into them itself. */
static int game_form(uint16_t f) { return f == HUMAN || f == 0x1F || f == 0x46 || f == 0x99 || f == 0xCE || f == 0x128; }
static int mod_form(uint16_t f) { return f > HUMAN && f <= FORM_MAX && !game_form(f); }

/* ---------------------------------------------------------------- holds: the forms' animations (1.6)
 * A model can only be built while its form's package is loaded. The model setup (main+0x27CAD0) first destroys the character's
 * model (main+0x69D0E0), and the model build (main+0x69DBE0) then returns without building anything when the package (definition
 * +0xC6) is not loaded. The model slot keeps its pointer to the destroyed model (slot +0xC40; the count, +0xC48, is 0), and the
 * model parameter job (main+0x6A10E0, run for the four players by main+0x7187C0) reads and writes the model through it every frame
 * without checking the count. Once the deferred release has freed that model and the memory is used again, the job reads a wild
 * pointer: the Link Play crashes of 1.5 (access violation "reading address 0xffffffffffffffff" in f_71006a10e0, right after a
 * player changed into a Pokemon, before its animations were loaded).
 * Up to 1.5 every change into a Pokemon whose animations were not loaded went through that window: the form was requested first,
 * the package when the model setup asked for it, and the model was built a second time once it had loaded. With three or four
 * players each game sees every other player's changes, so it happened far more often. Since 1.6 the form's packages are
 * requested and its motion set acquired BEFORE the form is requested (as the game does for the town's Pokemon), so the model is
 * built once, at once, with its animations. The holds stay while the character is in the form, going into it, or left it less
 * than RELEASE_MS ago: the old model is only freed (deferred) after the setup that replaced it, and a talk that turns the player
 * human for a moment no longer unloads the Pokemon. char_setup checks every model setup of a player in one of this mod's forms
 * anyway: one whose animations are not loaded (the game rebuilt the model by itself) is built as the human instead.
 * A world reset (h_motion_reset) releases every package and motion set: holds taken before it (gen) are forgotten, never released. */
#define HOLDS       4
#define RELEASE_MS  3000    /* a form's holds are given back this long after the character left it */
#define LOAD_MAX_MS 15000   /* a form whose package has not loaded in this time is given up */
enum { LOAD_WAIT, LOAD_READY, LOAD_FAILED, LOAD_NO_ROOM, LOAD_STUCK };
typedef struct {
    uint16_t form, res, pkg[2];   /* the form, its animation resource, its packages: the animations' and the model's (0: none) */
    uint8_t held[2], set, filled; /* package k requested by this mod; motion set acquired; res / pkg looked up */
    uint8_t ready, no_room;       /* LOAD_READY was logged; not requested: LOAD_NO_ROOM or LOAD_STUCK (1.9.1) */
    uint32_t gen;                 /* g_reset_gen when taken */
    uint32_t asked, used;         /* ms clock: packages requested; the character last in or going into the form */
#ifndef PAP_SWITCH
    uint32_t looked;              /* when the room was last looked at */
#endif
} Hold;
typedef struct { Hold h[HOLDS]; } Holds;
static _Atomic uint32_t g_reset_gen = 1;
static Holds g_holds;   /* the player's own: its update and model setup only */

/* ---------------------------------------------------------------- room (1.9.1)
 * The game keeps its textures, models and render targets in one graphics pool of fixed size (3.0.0: 3700 MB). Recompia makes the pool
 * larger for a higher render resolution, but only up to 4095 MB, which is enough for 2880x1620 (Render Scale 150 %). At 4K (200 %) the
 * render targets take about 550 MB more than that: 44 MB were left in a quiet house, and a player's full town was at 99 % at load.
 * A Pokemon takes 4 to 21 MB (Alcremie 17). When one piece of it does not fit, the game's resource manager sets RES_FAILED, which nothing in the
 * game ever clears: its loader thread then runs in circles, and no Pokemon, resident or object loads again until a restart. That is
 * what players saw as "after Alcremie no other Pokemon shows" (reports of 2026-12-12, all at 4K; made to happen here 2026-12-13).
 * 1.9.2: the pool gets the size Recompia meant to give it (see "a larger pool" below), so this is now the second line of defence.
 * So the mod looks before it asks: a package that is not loaded yet is requested only when the free blocks hold it and
 * GFX_SPARE_MB more (the game loads residents itself). When they do not, the player's last Pokemon is given back first (make_room).
 * The pool: [[[main + RES_MGR] + 0xF0] + 0x18] + 0x48B8 (the same in 2.0.1 and 3.0.0); its free blocks are a list of { offset, size,
 * next }, its used bytes are at +0x58. Most of a Pokemon is 1024 x 1024 textures, GFX_PIECE bytes each; a few forms have a larger one,
 * which needs one block of that size (FORMS: mb in all, piece the largest, measured form by form).
 * Not on a Switch or an emulator: there the pool is the console's, with room to spare. */
#ifndef PAP_SWITCH
#define RES_FLAGS     0x2C0
#define RES_FAILED    0x80000000u
#define GFX_PIECE     1399296ull
#define GFX_BLOCKS    0xC400      /* the most blocks the pool can have */
#define GFX_SPARE_MB  8
#define ROOM_LOOK_MS  200         /* look again this often while there is no room */
#define NO_ROOM(h)    ((h)->no_room)
#define LOOK_AGAIN(h, now) (!NO_ROOM(h) || (now) - (h)->looked >= ROOM_LOOK_MS)
static int loader_stuck(void) {
    uint64_t m = r64(MAIN + RES_MGR);
    uint32_t f = 0;
    return m && rd(m + RES_FLAGS, &f, 4) && (f & RES_FAILED);
}
/* The MB that pieces of GFX_PIECE find in the pool, and its largest free block. -1: not known (no pool there, or it keeps changing). */
static int gfx_room_mb(int *largest_mb) {
    uint64_t m = r64(MAIN + RES_MGR), dev = m ? r64(r64(m + 0xF0) + 0x18) : 0, pool = dev ? dev + 0x48B8 : 0;
    if (!pool || r64(pool) != MAIN + GFX_POOL_VT) return -1;
    for (int t = 0; t < 3; t++) {
        uint64_t used = r64(pool + 0x58), n = r64(pool + 0x30), pieces = 0, largest = 0;
        struct { uint64_t at, size, next; } b;
        int k = 0;
        for (; n && k < GFX_BLOCKS && rd(n, &b, sizeof b); k++, n = b.next) {
            pieces += b.size / GFX_PIECE;
            if (b.size > largest) largest = b.size;
        }
        *largest_mb = (int)(largest >> 20);
        if (!n && used == r64(pool + 0x58)) return (int)(pieces * GFX_PIECE >> 20);   /* else changed meanwhile by another thread */
    }
    return -1;
}
static int form_mb(uint16_t form, int *piece) {
    *piece = GFX_PIECE_MAX;
    for (int i = 0; i < FORM_COUNT; i++)
        if (FORMS[i].id == form) return *piece = FORMS[i].piece, FORMS[i].mb;
    return GFX_MB_MAX;
}
/* Is there room for the hold's packages (looked up, not requested yet)? Notes why not. */
static int hold_room(Hold *h, uint64_t mgr, uint32_t now) {
    int load = 0, was = h->no_room;
    h->no_room = 0, h->looked = now;
    for (int k = 0; k < 2; k++) load |= (uint16_t)(h->pkg[k] - 1) < PKG_MAX && !(uint32_t)game_call(FN_PKG_READY, mgr, h->pkg[k], 0);
    if (!load) return 1;   /* the game has it loaded (one lives here): nothing more to load */
    int largest = 0, piece, room = gfx_room_mb(&largest), need = form_mb(h->form, &piece);
    if (loader_stuck()) h->no_room = LOAD_STUCK;
    else if (room >= 0 && (room < need + GFX_SPARE_MB || largest < piece)) h->no_room = LOAD_NO_ROOM;
    if (h->no_room != was || !h->no_room)
        mt_logf(H, M, h->no_room ? MT_LOG_WARN : MT_LOG_INFO, "graphics memory: room for %d MB, largest block %d; %s needs %d + %d spare, a block of %d%s",
                room, largest, form_name(h->form), need, GFX_SPARE_MB, piece, h->no_room == LOAD_STUCK ? ": the game ran out of it before and loads nothing any more" :
                h->no_room ? ": not enough" : "");
    return !h->no_room;
}

/* ---------------------------------------------------------------- a larger pool (1.9.2)
 * Game 3.0.0 fills more of the pool than 2.0.1 did, and at 4K a player's grown town used all of it while the world loaded, before this
 * mod asked for anything (report of 2026-12-13: 0 MB free, RES_FAILED already set; Recompia issue 1302 is the same without a mod). Nothing
 * was left for the mod to give back, so looking first (1.9.1) could only refuse.
 * Recompia's pkp_gfx_heap.cpp wants the console's pool + 160 bytes per pixel above 1080p, 4652 MB at 4K, but stops at 4095 MB because the
 * game's allocator might keep 32-bit offsets. It does not (read in the code, 2.0.1 and 3.0.0): block offsets and sizes are u64
 * (main+0x17A5700 / 0x18EB9A0), what it returns is stored as 64 bits by every caller, and the pool's storage is set with a u64 size
 * (main+0x114A734). Recompia's own graphics layer takes pools up to 1 TB. So the mod adds what was cut off, at two places that
 * run once, at boot, right after Recompia's own hooks have written their sizes:
 *   gfx_arena  the memory setup (x1 = the sizes): the arena all graphics pools come from, at +0x48. First: a pool alone would not fit.
 *   gfx_pools  the graphics setup (x1 = the config): the general pool's size at +0x38, this pool's at +0x98.
 * Only when both hold exactly what Recompia writes for a render size whose pool it cut off; anything else (a lower resolution, a
 * Recompia that no longer cuts it off) is left alone. The render size comes from the general pool: + 56 bytes per pixel, whole MB. */
#define MB              0x100000ull
#define GENERAL_POOL    0x14C00000ull                                     /* the console's sizes */
#define RT_POOL         (GAME_300 ? 0xE7400000ull : 0xDAC00000ull)
#define ARENA           (GAME_300 ? 0x144407008ull : 0x137C07008ull)
#define POOL_CAP        0xFFF00000ull                                     /* Recompia's limit */
#define GENERAL_MAX_MB  333                                               /* + this many at 3840x2160, the largest render size it allows */
static uint32_t g_pool_general_mb, g_pool_extra_mb;                       /* set by gfx_arena: what the general pool grew by, what this mod adds */
/* The MB missing from the pool when Recompia made the general pool this many MB larger. 0: it was not cut off. */
static uint32_t pool_missing_mb(uint64_t general_mb) {
    if (!general_mb || general_mb > GENERAL_MAX_MB) return 0;
    uint64_t want = RT_POOL + (general_mb * MB / 56 * 160 + MB - 1) / MB * MB;
    return want > POOL_CAP ? (uint32_t)((want - POOL_CAP) / MB) : 0;
}
static int h_gfx_arena(MtHookCtx *c, void *u) {
    (void)u;
    uint64_t at = H->reg_get(c, 1) + 0x48, v = r64(at), least = ARENA + (POOL_CAP - RT_POOL);
    if (g_pool_extra_mb || v <= least || (v - least) % MB) return MT_CONTINUE;
    uint64_t general = (v - least) / MB;
    uint32_t extra = pool_missing_mb(general);
    if (!extra || H->mem_write(at, &(uint64_t){v + extra * MB}, 8) != MT_OK) return MT_CONTINUE;
    g_pool_general_mb = (uint32_t)general, g_pool_extra_mb = extra;
    return MT_CONTINUE;
}
static int h_gfx_pools(MtHookCtx *c, void *u) {
    (void)u;
    static int done;
    uint64_t cfg = H->reg_get(c, 1), general = cfg ? r64(cfg + 0x38) : 0, rt = cfg ? r64(cfg + 0x98) : 0;
    if (done || !g_pool_extra_mb) return MT_CONTINUE;
    done = 1;
    if (rt != POOL_CAP || general != GENERAL_POOL + g_pool_general_mb * MB) {
        mt_logf(H, M, MT_LOG_WARN, "graphics memory: pools of %u and %u MB, not what was expected: left alone", (unsigned)(general / MB), (unsigned)(rt / MB));
        return MT_CONTINUE;
    }
    w64(cfg + 0x98, rt + g_pool_extra_mb * MB);
    mt_logf(H, M, MT_LOG_INFO, "graphics memory: the pool for textures and models is %u MB instead of %u, for this render resolution",
            (unsigned)(rt / MB) + g_pool_extra_mb, (unsigned)(rt / MB));
    return MT_CONTINUE;
}
#else
#define NO_ROOM(h) 0
#define LOOK_AGAIN(h, now) 1
#define loader_stuck() 0
#define hold_room(h, mgr, now) 1
#endif

static void hold_clear(Hold *h) { memset(h, 0, sizeof *h); }
static void hold_release(Hold *h) {   /* gives back what this mod took for the form */
    uint64_t mgr = pkg_mgr();
    if (h->gen == atomic_load(&g_reset_gen) && mgr) {
        if (h->set) game_call(FN_MSET_REL, mgr, h->res, 0);
        for (int k = 1; k >= 0; k--)
            if (h->held[k]) game_call(FN_PKG_REL, mgr, h->pkg[k], 0);
    }
    hold_clear(h);
}
/* Looks the form up (its record from the model setup, else def_record) and requests its packages. */
static void hold_fill(Hold *h, uint64_t rec, uint32_t now) {
    uint64_t mgr = pkg_mgr();
    if (!rec) rec = def_record(h->form);
    if (!rec || !mgr) return;   /* not yet: tried again at the next look */
    uint64_t d = def_data(rec);
    uint16_t res = 0, model = 0;
    r16(d + DEF_RES, &res), r16(d + DEF_MODEL_PKG, &model);
    h->res = res;
    h->pkg[0] = res ? pkg_of(mgr, res) : 0;
    h->pkg[1] = model != h->pkg[0] ? model : 0;
    if (!hold_room(h, mgr, now)) return;   /* 1.9.1: looked at again at a later look */
    for (int k = 0; k < 2; k++) {
        if ((uint16_t)(h->pkg[k] - 1) >= PKG_MAX) h->pkg[k] = 0;
        else game_call(FN_PKG_REQ, mgr, h->pkg[k], 0), h->held[k] = 1;
    }
    h->filled = 1;
    h->asked = now;
    mt_logf(H, M, MT_LOG_INFO, "loading %s (form %u): animation resource %u, packages %u / %u", form_name(h->form), h->form, res,
            h->pkg[0], h->pkg[1]);
}
/* The holds of a form: found, or taken now (packages requested). NULL when every hold is in use. rec: the form's definition record
   when the caller has it (the model setup), else 0. */
CAVE2_FN static Hold *hold_take(Holds *hs, uint16_t form, uint64_t rec, uint64_t now_full) {
    uint32_t gen = atomic_load(&g_reset_gen), now = (uint32_t)now_full;
    Hold *h = NULL, *free_one = NULL;
    for (int i = 0; i < HOLDS; i++) {
        Hold *x = &hs->h[i];
        if (x->form && x->gen != gen) hold_clear(x);   /* taken before a world reset: the reset released it */
        if (x->form == form) h = x;
        else if (!x->form && !free_one) free_one = x;
    }
    if (!h) {
        if (!free_one) return NULL;
        h = free_one;
        h->form = form, h->gen = gen, h->asked = h->used = now;
    }
    if (!h->filled && LOOK_AGAIN(h, now)) hold_fill(h, rec, now);
    h->used = now;
    return h;
}
/* LOAD_READY once the form's packages are loaded; then its motion set is acquired (that binds the animations to it).
   A form whose definition could not be looked up counts as ready: the form is requested, and the model setup, which has the
   game's own record of it, takes the holds then (building the human until they are loaded, see prepare_model). */
CAVE2_FN static int hold_ready(Hold *h, uint64_t now_full) {
    uint32_t now = (uint32_t)now_full;
    uint64_t mgr = pkg_mgr();
    if (NO_ROOM(h)) return NO_ROOM(h);
    if (!h->filled) {
        static _Atomic int warned;
        if (!atomic_exchange(&warned, 1))
            mt_logf(H, M, MT_LOG_WARN, "cannot look up form %u's definition: its animations load at its first model setup", h->form);
        return LOAD_READY;
    }
    if (!mgr) return LOAD_WAIT;
    for (int k = 0; k < 2; k++)
        if (h->held[k] && !(uint32_t)game_call(FN_PKG_READY, mgr, h->pkg[k], 0))
            return loader_stuck() ? LOAD_STUCK : now - h->asked > LOAD_MAX_MS ? LOAD_FAILED : LOAD_WAIT;
    if (!h->set && h->res && motion_set_uses(motion_set(h->res)) >= 0) {
        game_call(FN_MSET_ACQ, mgr, h->res, 0);
        h->set = 1;
    }
    if (!h->ready) {
        h->ready = 1;
        mt_logf(H, M, MT_LOG_INFO, "%s (form %u) loaded in %u ms", form_name(h->form), h->form, now - h->asked);
    }
    return LOAD_READY;
}
/* Gives back the holds of forms the character left RELEASE_MS ago; a, b, c: the forms it is in or going into. */
static void holds_tick(Holds *hs, uint16_t a, uint16_t b, uint16_t c, uint64_t now_full) {
    uint32_t gen = atomic_load(&g_reset_gen), now = (uint32_t)now_full;
    for (int i = 0; i < HOLDS; i++) {
        Hold *h = &hs->h[i];
        if (!h->form) continue;
        if (h->gen != gen) hold_clear(h);
        else if (h->form == a || h->form == b || h->form == c) h->used = now;
        else if (now - h->used >= RELEASE_MS) {
            mt_logf(H, M, MT_LOG_DEBUG, "releasing %s (form %u)", form_name(h->form), h->form);
            hold_release(h);
        }
    }
}
/* The model setup of a player in one of this mod's forms (h_char_setup: x0 = the form's definition record, w8 = its animation
   resource, x25 + 0xE94 = where the game stores w8 next). Returns 0 when the form's animations are ready: the game builds the model
   with them. Otherwise 1: the human is built instead (its record, resource and current form), so the slot is never left without a
   model; the mod asks for the form again once it has loaded. */
static int prepare_model(MtHookCtx *c, Holds *hs, uint64_t ch, uint16_t form) {
    uint64_t now = now_ms(), rec = H->reg_get(c, 0);
    Hold *h = hold_take(hs, form, rec, now);
    if (h && hold_ready(h, now) == LOAD_READY) return 0;
    uint64_t human = def_record(HUMAN);
    uint16_t res = HUMAN_RES;
    if (human) {
        r16(def_data(human) + DEF_RES, &res);
        H->reg_set(c, 0, human);
    }
    H->reg_set(c, 8, res);
    w16(H->reg_get(c, 25) + C_MODEL_RES, res);
    w16(ch + P_FORM_NOW, HUMAN);   /* vfunc 0x1D0, which the rest of the setup asks */
    w8(ch + P_ISDITTO, 0);
    return 1;
}

static void request(uint64_t P, uint16_t state) {
    w16(P + P_FORM_WANT, state);
    w16(P + P_REQ_STATE, state);
    w16(P + P_REQ_ANIM, TRANSFORM_ANIM);
    w8(P + P_REQ_GO, 1);
    g_last_request = now_ms();
    g_settled_since = 0;
}
/* Asks for a form on the player once its animations are loaded (at once for the game's own forms, and when they are loaded). */
static void request_form(uint64_t P, uint16_t form) {
    if (mod_form(form)) {
        uint64_t now = now_ms();
        Hold *h = hold_take(&g_holds, form, 0, now);
        if (!h || hold_ready(h, now) != LOAD_READY) {
            if (g_load != form) g_load_since = now;
            g_load = form;
            return;
        }
    }
    g_load = 0;
    request(P, form);
}
#ifndef PAP_SWITCH
/* 1.9.0: game 3.0.0 has 25 forms more. On 2.0.1 their definitions are empty (an invisible player), so there they are refused. */
static int form_missing(uint16_t id) {
    for (int i = 0; !GAME_300 && i < FORM_COUNT; i++)
        if (FORMS[i].id == id) return FORMS[i].new_300;
    return 0;
}
#else
#define form_missing(id) 0
#endif
static void transform(uint64_t P, uint16_t form) {
    if (form_missing(form)) {
        say("Play as Pokemon: %s is only in game 3.0.0", form_name(form));
        return;
    }
    atomic_store(&g_form, form);
    g_wrong_since = g_revert_window = 0, g_reverts = 0;
    atomic_store(&g_interaction_at, 0);
    uint16_t id = 0;
    r16(P + P_ID, &id);
    mt_logf(H, M, MT_LOG_INFO, "transform: player id 0x%x into %s (form %u)", id, form_name(form), form);
#ifndef PAP_SWITCH
    {   /* 1.7.18: how to turn back, for players who never found it */
        char m[120];
        snprintf(m, sizeof m, "%s (%s turns you back)", form_name(form), turn_keys());
        say("Play as Pokemon: %s", m);
    }
#endif
    request_form(P, form);
}
static void turn_back(uint64_t P) {
    uint16_t cur = 0;
    atomic_store(&g_form, 0);
    g_load = 0;
    if (!r16(P + P_FORM_NOW, &cur) || cur != HUMAN) request(P, HUMAN);
    g_hop_until = 0;
    g_takeoff = g_descending = 0;
    g_wrong_since = 0;
    atomic_store(&g_interaction_at, 0);
}
#ifndef PAP_SWITCH
/* 1.9.1: no room for the form. The Pokemon the player is now, and the ones before it, take as much: the player turns human, holds_tick
   gives them back, and the next look finds their room. 1: wait for that. 0: nothing of the mod's is left to give back, and still no room. */
#define ROOM_WAIT_MS 2000   /* the game unloads a package this long after it was given back, at most */
static int make_room(uint64_t P, uint16_t form, uint64_t now) {
    static uint64_t given;   /* when the mod last held another form's packages */
    uint16_t cur = 0;
    uint8_t go = 1;
    int others = 0;
    for (int i = 0; i < HOLDS; i++) {
        const Hold *x = &g_holds.h[i];
        others |= x->form && x->form != form && (x->held[0] || x->held[1]);
    }
    if (!others) return now - g_load_since < ROOM_WAIT_MS || now - given < ROOM_WAIT_MS;
    given = now;
    if (r16(P + P_FORM_NOW, &cur) && mod_form(cur) && rd(P + P_REQ_GO, &go, 1) && !go && now - g_last_request >= REQUEST_GAP_MS) {
        mt_logf(H, M, MT_LOG_INFO, "giving %s back first to make room for %s", form_name(cur), form_name(form));
        say("Play as Pokemon: making room for %s", form_name(form));
        request(P, HUMAN);
    }
    return now - g_load_since < LOAD_MAX_MS;
}
#endif
/* The player's update: the form waiting for its animations is requested once they are loaded. */
static void load_tick(uint64_t P) {
    uint16_t form = g_load, cur = 0;
    if (!form) return;
    if (atomic_load(&g_form) != form) {   /* turned back, or another form chosen meanwhile */
        g_load = 0;
        return;
    }
    uint64_t now = now_ms();
    uint8_t go = 1;
    Hold *h = hold_take(&g_holds, form, 0, now);
    int st = h ? hold_ready(h, now) : now - g_load_since > LOAD_MAX_MS ? LOAD_FAILED : LOAD_WAIT;
    if (st == LOAD_WAIT) return;
#ifndef PAP_SWITCH
    if (st == LOAD_NO_ROOM && make_room(P, form, now)) return;
#endif
    if (st == LOAD_READY) {   /* one form change at a time, as ever */
        if (now - g_last_request < REQUEST_GAP_MS || !rd(P + P_REQ_GO, &go, 1) || go) return;
        g_load = 0;
        request(P, form);
        return;
    }
    g_load = 0;
#ifndef PAP_SWITCH
    if (st == LOAD_NO_ROOM || st == LOAD_STUCK) {
        mt_logf(H, M, MT_LOG_WARN, "%s (form %u): %s. Render resolution (Render Scale) 1440p or lower leaves the game more", form_name(form), form,
                st == LOAD_STUCK ? "the game ran out of graphics memory and loads nothing until a restart" : "no room in the game's graphics memory");
        say_for(8.0, st == LOAD_STUCK ? "Play as Pokemon: the game ran out of graphics memory (%s). Save, set Render resolution to 1440p or lower, restart"
                                      : "Play as Pokemon: no graphics memory left for %s. Set Render resolution to 1440p or lower and restart", form_name(form));
        if (st == LOAD_STUCK && r16(P + P_FORM_NOW, &cur) && mod_form(cur)) {   /* this one is loaded: stay it, it would not come back */
            atomic_store(&g_form, cur);
            return;
        }
    } else
#endif
    {
        mt_logf(H, M, MT_LOG_WARN, "%s (form %u): its animations did not load, staying as you are", form_name(form), form);
        say("Play as Pokemon: %s could not be loaded", form_name(form));
    }
    atomic_store(&g_form, 0);
    if (r16(P + P_FORM_NOW, &cur) && cur != HUMAN) request(P, HUMAN);
}

/* A form change rebuilds the player's model over several frames, partly on the game's worker threads. Requests are queued:
   the newest one waits until the last change is complete (and its animations loaded) and has been for a moment. (The crash when
   switching fast in 1.1.0 was most likely the empty model slot described under "holds", hit more often by fast changes.) */
static void want(int form, uint64_t delay) {
    g_want = form;
    g_want_after = now_ms() + delay;
}
static int settled(uint64_t P, uint64_t now) {
    uint64_t since = now - g_last_request;
    if (!g_last_request) return 1;
    if (since < REQUEST_GAP_MS) return 0;
    if (since > REQUEST_MAX_MS) return 1;
    uint16_t cur = 0, form = atomic_load(&g_form);
    uint8_t go = 1;
    if (!r16(P + P_FORM_NOW, &cur) || !rd(P + P_REQ_GO, &go, 1) || go || cur != (form ? form : HUMAN) || g_load) {
        g_settled_since = 0;
        return 0;
    }
    if (!g_settled_since) g_settled_since = now;
    return now - g_settled_since >= SETTLED_MS;
}
static void apply_wanted(uint64_t P) {
    if (g_want < 0) return;
    uint64_t now = now_ms();
    if (now < g_want_after || !settled(P, now)) return;
    int form = g_want;
    g_want = -1;
    if (form == atomic_load(&g_form)) return;
    if (form) transform(P, (uint16_t)form);
    else turn_back(P);
}

/* ---------------------------------------------------------------- settings */
#ifdef PAP_SWITCH
/* No settings on a Switch: everything on, each Pokemon's own ability, Normal flying speed. The Pokemon comes from the cheat. */
static void read_settings(void) {}
#else
static void read_settings(void) {
    const char *list = H->config_string(M, "list");
    const char *key = list && !strcmp(list, LIST_M_Z) ? "pokemon_m_z" : list && !strcmp(list, LIST_EXPERIMENTAL) ? "experimental" : "pokemon_a_l";
    int id = form_by_name(H->config_string(M, key));
    atomic_store(&g_selected, (uint16_t)(id > 0 ? id : DEFAULT_FORM));
    atomic_store(&g_fly, H->config_bool(M, "fly"));
    const char *speed = H->config_string(M, "fly_speed");
    atomic_store(&g_fly_top, speed && !strcmp(speed, "Slow") ? 250 : speed && !strcmp(speed, "Fast") ? 600 : 400);
    atomic_store(&g_cycle, H->config_bool(M, "cycle"));
    atomic_store(&g_messages, H->config_bool(M, "messages"));
    atomic_store(&g_abilities, H->config_bool(M, "abilities"));
    atomic_store(&g_interact, H->config_bool(M, "interact"));
    const char *ab = H->config_string(M, "ability");
    int kind = -1;
    for (int i = 0; ab && i < AB_KINDS; i++)
        if (!strcmp(ab, AB_NAMES[i])) kind = i;
    atomic_store(&g_ability, kind);
}
static void on_config(MtMod *mod, const char *key, void *user) {
    (void)mod, (void)key, (void)user;
    read_settings();
    atomic_store(&g_settings_changed, 1);   /* the player's next update applies it (game thread) */
}
#endif

/* ZL + D-pad Right / Left: the next / previous Pokemon in the A-Z list (experimental forms are left out). */
static void cycle(int dir) {
    uint16_t cur = selected();
    int at = -1;
    for (int i = 0; i < POKEMON_COUNT; i++)
        if (FORMS[i].id == cur) at = i;
    do at = at < 0 ? 0 : (at + dir + POKEMON_COUNT) % POKEMON_COUNT;
    while (form_missing(FORMS[at].id));   /* the first one is in both games */
    uint16_t form = FORMS[at].id;
    atomic_store(&g_selected, form);
    if (atomic_load(&g_form) || g_want > 0) {   /* transformed: turn into it once the player stops flicking through */
        want(form, CYCLE_PAUSE_MS);
        say("Play as Pokemon: %s", FORMS[at].name);
    } else {
#ifndef PAP_SWITCH
        char m[120];
        snprintf(m, sizeof m, "%s (%s to transform)", FORMS[at].name, turn_keys());
        say("Play as Pokemon: %s", m);
#endif
    }
}

static int key_down(const char *setting) {
    if (!MT_HOST_HAS(H, key_down) || !H->key_down) return 0;
    const char *k = H->config_string(M, setting);
    return k && *k && H->key_down(M, k);
}

/* A combo fires once when it becomes held (ZL and the button, in either order). */
static int combo(uint32_t now, uint32_t before, uint32_t dir) {
    uint32_t m = MT_PAD_ZL | dir;
    return (now & m) == m && (before & m) != m;
}

/* Which of the player's input the game does not get (pad_block), told to the host only when it changes. */
/* sticks: bit 0 the left stick, bit 1 the right (1.7.8: the emote list leaves the right stick, the camera, to the game) */
static void block(uint32_t buttons, int sticks) {
    static uint32_t cur_buttons;
    static int cur_sticks;
    if (buttons == cur_buttons && sticks == cur_sticks) return;
    cur_buttons = buttons, cur_sticks = sticks;
    if (!MT_HOST_HAS(H, pad_block) || !H->pad_block) return;
    MtPad m;
    memset(&m, 0, sizeof m);
    m.buttons = buttons;
    if (sticks & 1) m.lx = m.ly = 1;
    if (sticks & 2) m.rx = m.ry = 1;
    H->pad_block(M, 0, buttons || sticks ? &m : NULL);
}

static uint16_t g_emo_act;   /* the emote playing (emote_tick ends a looping one), 0 none */
static uint64_t g_emo_at, g_emo_rec, g_emo_old;   /* emote_tick: the motion record seen last, the one before the emote */
#ifdef PAP_SWITCH
/* No message box on a Switch, so no list: the cheat and ZL + D-pad Left / Right pick the Pokemon. */
static int g_menu, g_prev_key_menu;
static void menu_open(void) {}
static void emote_menu_open(void) {}
static void menu_tick(const MtPad *pad, uint32_t was, int key_menu) { (void)pad, (void)was, (void)key_menu; }
#else
/* ---------------------------------------------------------------- the menu
 * Modtopia has no drawing for mods, so the menu is its message box: a list of a few lines around the cursor, shown again
 * whenever it changes. While it is open the game gets no input from the player. The entries are FORMS (the Pokemon A to Z,
 * then the experimental forms); turning back is ZL + L3, so the player's own character is not one of them (1.7.1). It opens
 * on the Pokemon picked last (the one you are, or the one ZL + L3 turns you into). */
#define MENU_LINES 9
#define MENU_ENTRIES menu_count()
enum { NAV_UP = 1, NAV_DOWN = 2, NAV_LEFT = 4, NAV_RIGHT = 8, NAV_OK = 16, NAV_BACK = 32, NAV_PREV = 64, NAV_NEXT = 128 };
static int g_menu;   /* 0 closed, 1 open, 2 closed but waiting for the buttons to be let go */
static int g_menu_at, g_prev_key_menu;
static uint32_t g_nav_was;
static uint64_t g_nav_repeat, g_menu_shown;

/* 1.7.7: a second list, the emotes (g_menu_kind 1): residents' emote actions the form has, played on the player (animation only),
   numbered as in the sweep of 2026-11-30 (re/live/emotesweep_full.txt, form 3). Looping ones end after one pass (emote_tick). */
static int request_action(uint64_t P, uint16_t id);
static uint16_t action_now(uint64_t P);
static int action_free(uint16_t a);
static int form_can(uint16_t set, uint16_t act);
static uint16_t player_motion_set(uint64_t P);
static const uint16_t EMOTE_ACTS[] = {101, 145, 341, 695, 696, 697, 864, 865, 877, 882, 884, 885, 889, 890, 903, 904, 909, 964, 996, 998,
    1000, 1001, 1002, 1004, 1005, 1006, 1009, 1010, 1011, 1013, 1015, 1016, 1017, 1018, 1021, 1026, 1029, 1032, 1033, 1034, 1035, 1047,
    1048, 1049, 1052, 1062, 1064, 1065, 1078, 1082, 1086, 1093};
#define EMOTE_COUNT ((int)(sizeof EMOTE_ACTS / sizeof EMOTE_ACTS[0]))
static int g_menu_kind, g_emo_n;
static uint8_t g_emo_idx[EMOTE_COUNT];   /* the emotes the form has: indexes into EMOTE_ACTS */
/* 1.7.9: what each one looks like, as the testers named them (2026-12-01); emote 2 (action 145) is never listed */
static const char *const EMOTE_NAMES[EMOTE_COUNT] = {
    "Happy face", "", "Idle?", "Sleep (no intro)", "Fall asleep", "Wake up", "Come out of Poke Ball", "Go into Poke Ball",
    "Pick up / light melee", "Surprise", "Idle", "Light melee", "Fly (happy for non-fliers)", "Land (happy for non-fliers)",
    "Appear from habitat", "War cry", "Look around", "Take damage", "Happy dance", "Jump / happy dance", "Cautious look around",
    "Confused glance", "Happy dance", "Shout with its cry", "Dazed", "Surprise", "Shout with its cry, looping", "No", "Look around",
    "Surprise", "Pick up / light melee", "Powerful physical attack", "Special attack", "Special attack from the mouth", "Dazed",
    "Light damage", "Shrug off damage", "Faint", "Stand up from fainting", "Faint 2", "Stand up from fainting 2", "Surprise",
    "Shout with its cry", "Confused", "Look around", "Nod off, wake up", "Short melee attack / pick up", "Jump backwards",
    "Damage with a Poke Ball effect", "Special attack (its own)", "Surprised stare", "Jump"};
static char g_menu_label[64];
static int menu_count(void) { return g_menu_kind ? g_emo_n : FORM_COUNT; }
static const char *menu_name(int i) {
    if (!g_menu_kind) return FORMS[i].name;
    const char *what = EMOTE_NAMES[g_emo_idx[i]];
    if (what[0]) snprintf(g_menu_label, sizeof g_menu_label, "Emote %d: %s", g_emo_idx[i] + 1, what);
    else snprintf(g_menu_label, sizeof g_menu_label, "Emote %d", g_emo_idx[i] + 1);
    return g_menu_label;
}
static int any_key(const char *a, const char *b) {
    if (!MT_HOST_HAS(H, key_down) || !H->key_down) return 0;
    return H->key_down(M, a) || (b && H->key_down(M, b));
}
static void menu_show(void) {
    char t[1024];
    int n = snprintf(t, sizeof t, g_menu_kind ? "Emotes  (%d / %d)\n" : "Play as Pokemon  (%d / %d)\n", g_menu_at + 1, MENU_ENTRIES);
    int first = g_menu_at - MENU_LINES / 2;
    if (first > MENU_ENTRIES - MENU_LINES) first = MENU_ENTRIES - MENU_LINES;
    if (first < 0) first = 0;
    for (int i = first; i < first + MENU_LINES && i < MENU_ENTRIES && n < (int)sizeof t; i++)
        n += snprintf(t + n, sizeof t - (size_t)n, i == g_menu_at ? ">  %s  <\n" : "    %s\n", menu_name(i));
    if (n < (int)sizeof t)
        snprintf(t + n, sizeof t - (size_t)n, g_menu_kind ? "Up/Down: move   Left/Right: 10   A/Enter: play   B/Esc: close"
                                                          : "Up/Down: move   Left/Right: 10   L/R: letter   A/Enter: choose   B/Esc: close");
    if (MT_HOST_HAS(H, notify) && H->notify) H->notify(M, t, 2.0);
    g_menu_shown = now_ms();
}
static void menu_open(void) {
    g_menu_kind = 0;
    uint16_t cur = atomic_load(&g_form) ? atomic_load(&g_form) : selected();
    g_menu_at = 0;
    for (int i = 0; i < FORM_COUNT; i++)
        if (FORMS[i].id == cur) g_menu_at = i;
    g_menu = 1;
    g_nav_was = ~0u;   /* what is held now does not count as a press */
    block(0xFFFF, 3);
    menu_show();
}
static int g_emo_last;
static void emote_menu_open(void) {   /* D-pad Down while transformed */
    uint16_t form = atomic_load(&g_form), set = player_motion_set(player());
    g_emo_n = 0;
    for (int k = 0; k < EMOTE_COUNT; k++)
        if (EMOTE_ACTS[k] != 145   /* 1.7.8: hides the model and leaves it hidden */
            && form_can(set, EMOTE_ACTS[k])) g_emo_idx[g_emo_n++] = (uint8_t)k;
    mt_logf(H, M, MT_LOG_INFO, "emote list: %s, motion set %u: %d emotes", form_name(form), set, g_emo_n);
    if (!g_emo_n) {
        say("Play as Pokemon: %s has no emotes this mod knows", form_name(form));
        return;
    }
    g_menu_kind = 1;
    g_menu_at = g_emo_last < g_emo_n ? g_emo_last : 0;
    g_menu = 1;
    g_nav_was = ~0u;
    block(0xFFFF, 1);   /* the right stick (the camera) stays the game's */
    menu_show();
}
static void emote_play(int i) {
    uint64_t P = player();
    uint16_t act = EMOTE_ACTS[g_emo_idx[i]], a = P ? action_now(P) : 0;
    if (!P) return;
    g_emo_last = i;
    if (g_emo_act && a == g_emo_act) {   /* another emote still playing: end it first */
        MtCall c;
        memset(&c, 0, sizeof c);
        c.x[0] = r64(P + P_ACTIONS), c.x[1] = 1;
        H->call_guest(MAIN + FN_END_ACTION, &c);
        a = action_now(P);
    }
    int ok = action_free(a) ? request_action(P, act) : 0;
    g_emo_act = ok > 0 ? act : 0, g_emo_at = now_ms(), g_emo_rec = 0;
    { uint64_t t = r64(MAIN + ENTITY_TABLE), E = t ? r64(t + 0x58) : 0; g_emo_old = E ? r64(E + E_MOTION) : 0; }
    mt_logf(H, M, MT_LOG_INFO, "emote %d (action %u) as %s: %s", g_emo_idx[i] + 1, act, form_name(atomic_load(&g_form)),
            ok > 0 ? "playing" : !action_free(a) ? "busy" : "refused");
}
static void menu_close(const char *text) {
    g_menu = 2;
    if (MT_HOST_HAS(H, notify) && H->notify) H->notify(M, text, 1.5);
}
/* The first entry whose name starts with another letter than the cursor's, forwards or backwards (Pokemon only). */
static int menu_letter(int dir) {
    int i = g_menu_at;
    if (i >= POKEMON_COUNT) return dir > 0 ? 0 : POKEMON_COUNT - 1;   /* from the experimental forms: back into the Pokemon */
    char c = FORMS[i].name[0];
    while (i >= 0 && i < POKEMON_COUNT && FORMS[i].name[0] == c) i += dir;
    if (i < 0) return FORM_COUNT - 1;   /* off the start: to the end, as Up does */
    if (i >= POKEMON_COUNT) return i < FORM_COUNT ? i : 0;
    if (dir < 0)   /* backwards: to the first name of that letter */
        while (i > 0 && FORMS[i - 1].name[0] == FORMS[i].name[0]) i--;
    return i;
}
static void menu_tick(const MtPad *pad, uint32_t was, int key_menu) {
    uint32_t b = pad->buttons, nav = 0;
    uint64_t now = now_ms();
    (void)was;
    if (g_menu == 2) {   /* closed: give the game its input back once nothing is held (or A / B would act in the game) */
        if (!b && !any_key("Return", "Escape")) {
            g_menu = 0;
            block(0, 0);
        }
        return;
    }
    if ((b & MT_PAD_UP) || pad->ly > 20000 || any_key("Up", NULL)) nav |= NAV_UP;
    if ((b & MT_PAD_DOWN) || pad->ly < -20000 || any_key("Down", NULL)) nav |= NAV_DOWN;
    if ((b & MT_PAD_LEFT) || any_key("Left", "PageUp")) nav |= NAV_LEFT;
    if ((b & MT_PAD_RIGHT) || any_key("Right", "PageDown")) nav |= NAV_RIGHT;
    if ((b & MT_PAD_A) || any_key("Return", "Keypad Enter")) nav |= NAV_OK;
    if ((b & MT_PAD_B) || any_key("Escape", "Backspace") || key_menu) nav |= NAV_BACK;
    if (b & MT_PAD_L) nav |= NAV_PREV;
    if (b & MT_PAD_R) nav |= NAV_NEXT;
    uint32_t pressed = nav & ~g_nav_was, moves = NAV_UP | NAV_DOWN | NAV_LEFT | NAV_RIGHT;
    if (g_nav_was == ~0u) pressed = 0;
    if (pressed & moves) g_nav_repeat = now + 350;
    else if ((nav & moves) && (nav & moves) == (g_nav_was & moves) && now >= g_nav_repeat) {   /* held: repeat */
        pressed |= nav & moves;
        g_nav_repeat = now + 70;
    }
    g_nav_was = nav;

    if (pressed & NAV_BACK) {
        menu_close("Play as Pokemon: closed");
        return;
    }
    if ((pressed & NAV_OK) && g_menu_kind) {   /* play it; the list stays open to try the next */
        emote_play(g_menu_at);
        menu_show();
        return;
    }
    if (pressed & NAV_OK) {
        atomic_store(&g_selected, FORMS[g_menu_at].id);
        want(FORMS[g_menu_at].id, 0);
        menu_close(menu_name(g_menu_at));
        return;
    }
    int at = g_menu_at;
    if (pressed & NAV_UP) at--;
    if (pressed & NAV_DOWN) at++;
    if (pressed & NAV_LEFT) at = at == 0 ? -1 : at < 10 ? 0 : at - 10;
    if (pressed & NAV_RIGHT) at = at == MENU_ENTRIES - 1 ? MENU_ENTRIES : at + 10 > MENU_ENTRIES - 1 ? MENU_ENTRIES - 1 : at + 10;
    if ((pressed & NAV_PREV) && !g_menu_kind) at = menu_letter(-1);
    if ((pressed & NAV_NEXT) && !g_menu_kind) at = menu_letter(1);
    at = (at + MENU_ENTRIES) % MENU_ENTRIES;   /* off one end: to the other */
    if (at != g_menu_at) {
        g_menu_at = at;
        menu_show();
    } else if (now - g_menu_shown >= 1000) menu_show();   /* keep the message up */
}

#endif

/* Something in hand to place (a block, furniture): the game raises and lowers it with ZL + D-pad Up / Down, so ZL + D-pad Down
   is not the ability then. Found live 2026-11-23 (memory diffs, hands empty vs a block): P+0x53A8 is 2 in the item-in-hand
   mode (also in the moment between two items or after placing), u16 P+0x2AD8 the item held (0xFFFF none), P+0x36A0 the
   placement preview (flickers to 0 while the item changes). Any of them counts. */
CAVE2_FN static int item_in_hand(uint64_t P) {
    uint32_t mode = 0;
    uint16_t item = 0xFFFF;
    uint8_t preview = 0;
    if (!P) return 0;
    rd(P + P_HAND_MODE, &mode, 4), r16(P + P_HAND_ITEM, &item), rd(P + P_PREVIEW, &preview, 1);
    return mode == 2 || item != 0xFFFF || preview;
}

/* 1.7.7.1: D-pad Down / Up are the game's in its menus. The game runs its field button handlers (main+0x312A98..0x312B20) only
   while the three bytes at P+0xA9EA are 0 (crafting sets +0xA9EA, a talk +0xA9EA and +0xA9EC); the main menu and the bag set
   P+0x53A8 to 1. Found live 2026-11-30 (re/live/fieldgate.py). */
/* The Start menu sets none of those: the game's own "a menu is open" query FUN_A86D5C(pad 0) (called by the field button handler
   main+0x31618C) is: obj = [[main+0x3483FB8]]; open if [[obj+0x10F8]+8] != 0 or [obj+0x1240] != 0. Found live 2026-11-30
   (re/live/menuq.py: true exactly while the Start menu or the bag is open). */
static int game_menu_open(void) {
    uint64_t o = r64(r64(MAIN + MENU_MGR_PTR)), x = o ? r64(o + 0x10F8) : 0;
    return o && ((x && r64(x + 8)) || r64(o + MENU_OPEN_B));
}
static int in_field(uint64_t P) {
    uint8_t busy[3] = {1, 1, 1};
    uint32_t mode = 1;
    if (!P || !rd(P + P_FIELD_BUSY, busy, 3) || !rd(P + P_HAND_MODE, &mode, 4)) return 0;
    return mode != 1 && !busy[0] && !busy[1] && !busy[2] && !game_menu_open();
}

static void buttons(uint64_t P) {
    MtPad pad;
    memset(&pad, 0, sizeof pad);
    if (MT_HOST_HAS(H, pad_read) && H->pad_read) H->pad_read(M, 0, &pad);
    uint32_t b = pad.buttons, was = g_prev_buttons;
    g_prev_buttons = b;
    g_lx = pad.lx, g_ly = pad.ly;
    int kon = key_down("key_transform"), koff = key_down("key_turn_back");
    int key_on = kon && !g_prev_key_on, key_off = koff && !g_prev_key_off;
    g_prev_key_on = kon, g_prev_key_off = koff;
#ifndef PAP_SWITCH   /* 1.7.18: one key both ways (F4 by default): players without a controller could not find how to turn back */
    int ktog = key_down("key_toggle"), key_toggle = ktog && !g_prev_key_toggle;
    g_prev_key_toggle = ktog;
#else
    int key_toggle = 0;
#endif

    int kmenu = key_down("key_menu"), key_menu = kmenu && !g_prev_key_menu;
    g_prev_key_menu = kmenu;
    int kab = key_down("key_ability"), key_ability = kab && !g_prev_key_ability;
    g_prev_key_ability = kab;
    g_ab_press = PRESS_NONE;

    if (g_menu) {
        menu_tick(&pad, was, key_menu);
        apply_wanted(P);
        return;
    }
    /* The stick clicks belong to the combos while ZL is held: the game does not see them then. While transformed with
       interacting on, ZR is this mod's alone (flying, the ability): with isDitto 0 the game would start its human ZR action. */
    uint32_t hide = (b & MT_PAD_ZL) ? MT_PAD_LSTICK | MT_PAD_RSTICK : 0;
    if (atomic_load(&g_interact) && atomic_load(&g_form) && (atomic_load(&g_abilities) || atomic_load(&g_fly))) hide |= MT_PAD_ZR;
    int transformed = atomic_load(&g_form) || g_want > 0;
    /* While transformed, D-pad Down opens the mod's emote list instead of the game's emote wheel (whose human emotes a Pokemon
       cannot play), except with ZL (the ability; with an item in hand the game's lowering) or an item in hand (1.7.7). */
    int emote_btn = atomic_load(&g_form) && !(b & MT_PAD_ZL) && !item_in_hand(P) && in_field(P);
    if (emote_btn) hide |= MT_PAD_DOWN;
    block(hide, 0);
    /* With something in hand to place, ZL + D-pad Left / Right rotate it and ZL + D-pad Down lowers it (the game's own), so
       they are not the picking or the ability then (1.7.1) */
    int holding = item_in_hand(P), pick = atomic_load(&g_cycle) && !holding;
    if (key_menu || combo(b, was, MT_PAD_RSTICK)) menu_open();
    else if (emote_btn && (b & MT_PAD_DOWN) && !(was & MT_PAD_DOWN)) emote_menu_open();
    else if (combo(b, was, MT_PAD_LSTICK) || key_toggle) want(transformed ? 0 : selected(), 0);   /* ZL + L3 (or F4): there and back */
    else if (key_on) want(selected(), 0);
    else if (key_off) want(0, 0);
    else if (pick && combo(b, was, MT_PAD_RIGHT)) cycle(1);
    else if (pick && combo(b, was, MT_PAD_LEFT)) cycle(-1);
    else if (atomic_exchange(&g_settings_changed, 0) && atomic_load(&g_form) && atomic_load(&g_selected) != atomic_load(&g_form))
        want(atomic_load(&g_selected), 0);   /* a new Pokemon picked in the settings while transformed */
    /* The ability: ZL + D-pad Down (not with an item in hand), ZR alone (abilities() leaves it to flying Pokemon), or its key */
    if (combo(b, was, MT_PAD_DOWN)) g_ab_press = holding ? PRESS_NONE : PRESS_COMBO;
    else if ((b & MT_PAD_ZR) && !(was & MT_PAD_ZR) && !(b & MT_PAD_ZL)) g_ab_press = PRESS_ZR;
    else if (key_ability) g_ab_press = PRESS_KEY;
    apply_wanted(P);
}

/* Some of the game's form changes skip RequestState. Talking to most Pokemon turns the player human through h_to_human's
   function (the ones that comment on the transformation don't): the player stays human until the game stopped asking for
   INTERACTION_QUIET_MS and the player walks off, then turns back into the Pokemon. Any other time, a form other than the chosen
   one that stays for REVERT_WAIT_MS with no request under way is undone, as ZL + L3 would. If the game keeps doing it (more than REVERT_LIMIT times in REVERT_WINDOW_MS),
   the player is left as the game wants and counts as turned back: ZL + L3 transforms again. */
static void keep_form(uint64_t P) {
    uint16_t form = atomic_load(&g_form), cur = 0;
    uint8_t go = 1;
    uint32_t perms = 0;
    uint64_t now = now_ms(), gm = r64(MAIN + GAME_MGR), ia = atomic_load(&g_interaction_at);
    if (!ia) g_interaction_start = 0;
    if (form && ia) {   /* an interaction (talking) turned the player human: back once it is over and the player walks off */
        if (!g_interaction_start) g_interaction_start = ia;
        g_wrong_since = 0;
        int walking = g_lx > WALK_STICK || g_lx < -WALK_STICK || g_ly > WALK_STICK || g_ly < -WALK_STICK;
        if (now - ia < INTERACTION_QUIET_MS || g_menu || !walking) {
            g_walk_since = 0;
            return;
        }
        if (!g_walk_since) g_walk_since = now;
        if (now - g_walk_since < WALK_MS) return;
        atomic_store(&g_interaction_at, 0);
        mt_logf(H, M, MT_LOG_INFO, "the interaction is over (%llu ms): back into %s", (unsigned long long)(ia - g_interaction_start), form_name(form));
        g_interaction_start = g_walk_since = 0;
        if (g_want < 0 && !g_load && r16(P + P_FORM_NOW, &cur) && cur != form && rd(P + P_REQ_GO, &go, 1) && !go) request_form(P, form);
        return;
    }
    if (!form || g_want >= 0 || g_load || !gm || !rd(gm + GM_PERMISSIONS, &perms, 4) || !perms || !r16(P + P_FORM_NOW, &cur)
        || !rd(P + P_REQ_GO, &go, 1) || go || cur == form || now - g_last_request < REQUEST_GAP_MS) {
        g_wrong_since = 0;
        return;
    }
    if (!g_wrong_since) g_wrong_since = now;
    if (now - g_wrong_since < REVERT_WAIT_MS) return;
    g_wrong_since = 0;
    if (!g_revert_window || now - g_revert_window > REVERT_WINDOW_MS) g_revert_window = now, g_reverts = 0;
    if (++g_reverts > REVERT_LIMIT) {
        mt_logf(H, M, MT_LOG_INFO, "the game keeps turning the player into form %u: leaving it", cur);
        atomic_store(&g_form, 0);
        g_hop_until = 0;
        g_takeoff = g_descending = 0;
        say("Play as Pokemon: the game turned you back (%s to transform again)", turn_keys());
        return;
    }
    mt_logf(H, M, MT_LOG_INFO, "the game turned the player into form %u: back into %s (form %u)", cur, form_name(form), form);
    request_form(P, form);
}

/* ---------------------------------------------------------------- interacting (1.7)
 * Setting a form sets the player's isDitto byte (P+0x378D, FUN_71002f2058) to 1 for every form but the human: the game then treats
 * the player as its Ditto blob and skips the human's things, so a transformed player could not open doors, use the crafting bench,
 * open the bag or build (placement preview main+0x3DD63C, held item 0x277BF4 / 0x278598, menu check 0x259EE4, event queue
 * 0x45D5A0 and more). Tested live (2026-11-21): with it at 0 all of these work for a Pokemon, and so do the abilities, but ZR then
 * also starts the human's ZR action (ACT_HUMAN_ZR), which buttons() hides from the game. The game writes the byte only when the form
 * changes, so once the mod's form is in place and settled this sets it to 0 (back to 1 when the setting is turned off). */
static void interact_tick(uint64_t P) {
    uint16_t form = atomic_load(&g_form), cur = 0, pend = 0;
    uint8_t go = 1, ditto = 0, target = atomic_load(&g_interact) ? 0 : 1;
    static uint16_t told;
    if (!form || g_load || !r16(P + P_FORM_NOW, &cur) || cur != form || !mod_form(cur)) return;
    if (!rd(P + P_REQ_GO, &go, 1) || go || !r16(P + P_REQ_STATE, &pend) || pend || now_ms() - g_last_request < REQUEST_GAP_MS) return;
    if (!rd(P + P_ISDITTO, &ditto, 1) || ditto == target) return;
    w8(P + P_ISDITTO, target);
    if (told != cur || target) {
        told = target ? 0 : cur;
        mt_logf(H, M, MT_LOG_INFO, "interacting: %s (form %u) %s", form_name(cur), cur, target ? "back to the game's Pokemon rules (setting off)" : "can use doors, the bench, the bag and build");
    }
}

/* Seats. What a player is busy with is [main+0x35650E8] + 0x140 + 4 * slot (-1 none). Sitting while transformed set it to 15 and
   it stayed: the seat waits for a sit motion a Pokemon does not have, and menus, moves, prompts and walking stayed locked, even as
   the human, until the save was reloaded (found live 2026-11-21). Using a placed object goes through FUN_710074FB80 (kind,
   start/stop, cell, player slot), which sets that: a chair is kind 6 (15), a bed kind 7 (16), a box kind 8 (17), the crafting bench
   kind 9 (18), and doors do not go through it (logged live 2026-11-22). A chair's FUN_71007C1838 (x0 the object, w3 bit 0 = only
   asking whether it can be used) and a bed's FUN_710079D948 (the same in w2) start the sit / lie-down motion (FUN_7100722B30 /
   0x7232C0) before they get there, so for the transformed player both answer "no" at their entry, before they change anything:
   pressing A at a chair or bed does nothing (the prompt still shows). The acting player is [[PLAYER_GLOBAL] + 0x30], or + 0x38
   when the object's bit 13 of +10 is set and [main+0x3561880] + 0x232 is set (FUN_71000207d4), as both functions pick it.
   Confirmed in game 2026-11-22. */
CAVE2_FN static int no_seat(MtHookCtx *c, int ask_reg, const char *what) {
    uint64_t obj = H->reg_get(c, 0), g = r64(MAIN + PLAYER_GLOBAL), P = player(), net = r64(MAIN + NET_GLOBAL);
    uint16_t flags = 0, cur = 0;
    uint8_t second = 0;
    static uint64_t told;
    if (!P || !g || !rd(obj + 10, &flags, 2)) return MT_CONTINUE;
    if (((flags >> 13) & 1) && net) rd(net + 0x232, &second, 1);
    if (r64(g + G_PLAYER + (second ? 8 : 0)) != P || !r16(P + P_FORM_NOW, &cur) || !mod_form(cur)) return MT_CONTINUE;
    if (told != obj && !(H->reg_get(c, ask_reg) & 1)) {
        told = obj;
        mt_logf(H, M, MT_LOG_INFO, "no %s for %s (form %u): a Pokemon would be stuck there", what, form_name(cur), cur);
    }
    H->reg_set(c, 0, 0);
    return MT_HANDLED;
}
/* Hand attachments. The player's attachment manager is P+0xFB0 (14 slots of 0x50 from +0x10, each with a fixed kind at +0x18:
   1, 3, 4, 2, 7, 74, 90; +0x5BA on). FUN_71002A5D5C (x0 the manager, w1 model id, ..., w5 kind, x6 placement or 0) puts a model
   on the human's hand, FUN_71002A5150 (manager, kind) takes it off. Picking an item up attaches it as kind 7, slot 4 (found live
   2026-11-22 with hardware write watchpoints, re/live/watchw.py: P+0x1100 = the slot's model, P+0x110C = 0x3E9, the manager's
   +0x556 = P+0x1506 set to 1). A Pokemon has no such hand: the item stayed at its feet until the bag or a form change took it
   off. A Pokemon holds nothing, so for a transformed player nothing is attached (confirmed in game 2026-11-22).
   1.7.1: the same for the other players shown here as a Pokemon (Link Play): their pickups stuck to their Pokemon's face on this
   screen until they opened the bag (seen with three players, 2026-11-23). */
static int remote_shown(uint64_t ch);   /* Link Play, below */
CAVE2_FN static int h_attach(MtHookCtx *c, void *u) {
    (void)u;
    uint64_t P = player(), ch = H->reg_get(c, 0) - P_ATTACH;
    uint16_t cur = 0;
    uint32_t kind = (uint32_t)H->reg_get(c, 5) & 0xFF;
    static uint32_t told, told_remote;
    int own = P && ch == P, other = !own && remote_shown(ch);
    if ((!own && !other) || !r16(ch + P_FORM_NOW, &cur) || !mod_form(cur)) return MT_CONTINUE;
    uint32_t *t = own ? &told : &told_remote;
    if (kind < 32 && !(*t >> kind & 1)) {
        *t |= 1u << kind;
        mt_logf(H, M, MT_LOG_INFO, "nothing in hand for %s%s (form %u): attachment kind %u, model %u", own ? "" : "another player's ",
                form_name(cur), cur, kind, (unsigned)(H->reg_get(c, 1) & 0xFFFF));
    }
    return MT_HANDLED;
}
/* Drowning (1.7.1). Without Surf (function flag 0x94) a player in deep water drowns: FUN_71002DD384 (x0 the character, every frame
   in water) starts action 875 (FUN_71007101E0(entity, 875)) and sets P+0x2427 bit 2 and P+0x5A49. On the human the action's motions
   (690 -> 693, bubbles and a sound) take it back to the shore. A Pokemon floats with its own swim motions, but about 6 s in the
   water the same check drowned it: it has no motion 690, so it played a stand-in and stayed in action 875 for good, stuck (seen as
   Cramorant 2026-11-25, re/live/swimrec.py). A Pokemon swims, so for one the check is skipped: no bubbles, no sound, no stuck. And
   one already in it (turned into a Pokemon while drowning) is let out by drown_tick: the action ended, both marks cleared. */
#define ACT_DROWN    875
static uint16_t action_now(uint64_t P);   /* below */
static int h_drown(MtHookCtx *c, void *u) {
    (void)u;
    uint64_t P = player(), ch = H->reg_get(c, 0);
    uint16_t cur = 0;
    static uint16_t told;
    int own = P && ch == P;
    if ((!own && !remote_shown(ch)) || !r16(ch + P_FORM_NOW, &cur) || !mod_form(cur)) return MT_CONTINUE;
    if (own && told != cur) {
        told = cur;
        mt_logf(H, M, MT_LOG_INFO, "%s (form %u) swims: no drowning", form_name(cur), cur);
    }
    return MT_HANDLED;
}
/* Diving (1.7.1). FUN_710069E1E0(character) -> 1 when the player has learnt Dive (function flag 0x94): the underwater face, the camera
   under the surface and the bubbles and sound of going under use it (with Dive learnt the user saw none of the drowning bubbles and
   a level camera under water, as the human and as a Pokemon, 2026-11-25). A Pokemon swims, so for one it is always yes. */
static int h_can_dive(MtHookCtx *c, void *u) {
    (void)u;
    uint64_t P = player(), ch = H->reg_get(c, 0);
    uint16_t cur = 0;
    if (!ch || (ch != P && !remote_shown(ch)) || !r16(ch + P_FORM_NOW, &cur) || !mod_form(cur)) return MT_CONTINUE;
    H->reg_set(c, 0, 1);
    return MT_HANDLED;
}
/* The game also reads the Dive flag directly about a hundred times (FUN_71000377CC / FUN_7100113F10(flag, ...)), the camera under the
   surface and the bubbles going under among them: with only can_dive the user still saw both without Dive learnt (2026-11-25). So
   the flag getter answers "learnt" for flag 0x94 while the player is a Pokemon; every other flag, and the human, are the game's. */
#define FLAG_DIVE 0x94
static int h_flag_get(MtHookCtx *c, void *u) {
    (void)u;
    if (((uint32_t)H->reg_get(c, 0) & 0xFF) != FLAG_DIVE || !atomic_load(&g_form)) return MT_CONTINUE;
    uint64_t P = player();
    uint16_t cur = 0;
    if (!P || !r16(P + P_FORM_NOW, &cur) || !mod_form(cur)) return MT_CONTINUE;
    H->reg_set(c, 0, 1);
    return MT_HANDLED;
}
CAVE2_FN static void drown_tick(uint64_t P) {
    uint16_t cur = 0;
    uint8_t bits = 0;
    uint64_t ctl = r64(P + P_ACTIONS);
    MtCall c;
    if (!ctl || action_now(P) != ACT_DROWN || !r16(P + P_FORM_NOW, &cur) || !mod_form(cur)) return;
    memset(&c, 0, sizeof c);
    c.x[0] = ctl, c.x[1] = 1;
    H->call_guest(MAIN + FN_END_ACTION, &c);
    w8(P + P_DROWNING, 0);
    if (rd(P + P_DROWN_BITS, &bits, 1)) w8(P + P_DROWN_BITS, bits & ~4u);
    mt_logf(H, M, MT_LOG_INFO, "%s (form %u) was drowning: let out%s", form_name(cur), cur, action_now(P) == ACT_DROWN ? ", but the action still plays" : "");
}
static int h_chair_use(MtHookCtx *c, void *u) { (void)u; return no_seat(c, 3, "sitting"); }
static int h_bed_use(MtHookCtx *c, void *u) { (void)u; return no_seat(c, 2, "lying down"); }

static void remote_model(MtHookCtx *c, uint64_t ch, uint16_t res);   /* Link Play, below */

static int h_char_setup(MtHookCtx *c, void *u) {   /* strh w8, [x25, #0xe94]: w8 = resource ID, x19 = character */
    (void)u;
    uint64_t P = player();
    if (!P || H->reg_get(c, 19) != P) {
        if (P) remote_model(c, H->reg_get(c, 19), (uint16_t)H->reg_get(c, 8));
        return MT_CONTINUE;
    }
    /* The model being built is of the current form (vfunc 0x1D0). The human and the game's own forms are the game's business:
       their animations are always loaded, and the mod never takes or gives back a hold on them (before 1.5 it did, and after a
       world reset that release took the game's own hold on the human animations away). One of this mod's forms is built only
       with its animations loaded (prepare_model): the mod's own requests always wait for that, so this only acts when the game
       rebuilt the model by itself. */
    uint16_t res = (uint16_t)H->reg_get(c, 8), form = atomic_load(&g_form), cur = 0;
    r16(P + P_FORM_NOW, &cur);
    w16(H->reg_get(c, 25) + C_MODEL_RES, res);   /* the store this hook point replaces, first (the game repeats it) */
    if (!mod_form(cur)) return MT_CONTINUE;
    mt_logf(H, M, MT_LOG_DEBUG, "the player's model: animation resource %u (form %u)", res, cur);
    if (prepare_model(c, &g_holds, P, cur)) {
        mt_logf(H, M, MT_LOG_INFO, "the game builds the player as %s (form %u) before its animations are loaded: as the human until they are",
                form_name(cur), cur);
        if (form == cur && g_load != cur) g_load = cur, g_load_since = now_ms();
        g_last_request = now_ms();   /* the next form change no sooner than REQUEST_GAP_MS after this one */
        g_settled_since = 0;
    }
    return MT_CONTINUE;
}

/* ---------------------------------------------------------------- flying (v0.7, controls 1.5)
 * Species whose motion 7 is a flying motion (info byte 0x22) can fly: ZR on foot starts the native hover (no gravity),
 * ZR while flying rises, ZL descends and lands once the height stops changing, ZL + ZR drops. A held D-pad direction or stick click
 * belongs to the combos.
 *
 * 1.5: climbing and descending speed up and slow down like a ship instead of jumping straight to one speed: a press starts at
 * FLY_START of the top speed (setting fly_speed), holding speeds up to the top in FLY_RAMP_S, letting go slows to a hover in
 * FLY_BRAKE_S, and the other trigger first slows down. So a tap moves a little and holding goes far. All of it is in centimetres
 * per second of real time: up to 1.4 the mod wrote one fixed vertical speed (7) every frame, and the game's step changes with the
 * frame rate in Recompia (each frame counts as 1/60 s at 60 fps or less, shorter above), so how far a press took you depended on the
 * frame rate. How far one unit of the game's vertical speed (E_VY) moves the player in a second is measured in flight (g_fly_unit),
 * so the speeds hold whether the game scales it by its step or not. */
#define FLY_START   0.30f   /* a press starts at this part of the top speed */
#define FLY_RAMP_S  0.50f   /* holding: from there to the top speed in this many seconds */
#define FLY_BRAKE_S 0.25f   /* letting go: from the top speed to a hover in this many seconds */
#define FLY_HOP_CMS 240.0f  /* the landing hop */
#define FLY_UNIT_MIN 15.0f  /* the measured unit is kept within these (cm/s): beyond them a measurement is a bump or a block */
#define FLY_UNIT_MAX 400.0f
static float g_fly_vy;               /* the climbing speed the mod flies at (cm/s, + up) */
static float g_fly_unit = 60.0f;     /* cm/s one unit of E_VY moves the player (60: the game's step is 1/60 s per frame) */
static float g_fly_wrote, g_fly_y;   /* the speed written last frame (0: none) and the height then */
static uint64_t g_fly_us;
static int g_fly_samples;
static float g_fly_logged;

static float approach(float v, float to, float step) {
    if (v < to) return v + step > to ? to : v + step;
    return v - step < to ? to : v - step;
}
/* The climbing speed for this frame, from the triggers (target: +1 up, -1 down, 0 hover), dt seconds after the last one. */
static void fly_speed(int target, float dt) {
    float top = (float)atomic_load(&g_fly_top), start = top * FLY_START, accel = (top - start) / FLY_RAMP_S, brake = top / FLY_BRAKE_S;
    if (target > 0 && g_fly_vy >= 0) g_fly_vy = g_fly_vy < start ? start : approach(g_fly_vy, top, accel * dt);
    else if (target < 0 && g_fly_vy <= 0) g_fly_vy = g_fly_vy > -start ? -start : approach(g_fly_vy, -top, accel * dt);
    else g_fly_vy = approach(g_fly_vy, 0.0f, brake * dt);   /* let go, or the other trigger: slow down first */
}
/* The last frame wrote a speed: how far the player moved since tells what one unit of E_VY is worth. */
static void fly_measure(float wrote, float dy, float dt) {
    if (wrote > -0.3f && wrote < 0.3f) return;
    float unit = dy / dt / wrote;
    if (unit < FLY_UNIT_MIN || unit > FLY_UNIT_MAX) return;   /* blocked (a ceiling, the ground) or pushed */
    g_fly_unit += 0.15f * (unit - g_fly_unit);
    g_fly_samples++;
    float change = g_fly_unit / (g_fly_logged > 0 ? g_fly_logged : 1.0f);
    if (g_fly_samples >= 30 && (g_fly_logged == 0 || change > 1.25f || change < 0.8f)) {
        g_fly_logged = g_fly_unit;
        mt_logf(H, M, MT_LOG_INFO, "flying: one unit of vertical speed moves %.0f cm a second (frames of %.1f ms)", g_fly_unit, dt * 1000.0f);
    }
}
/* 1.7.1: flying forward. From the hover the game starts a slow flight (a light tilt) or a fast one, by the move command its
   transitions test (+0x22 type 0x0B, +0x24 9 slow / 8 fast). The slow start has no way to the fast flight: pushing the stick
   further did nothing until its animation ended (1-2 s, measured live 2026-11-23 as Cramorant: motions 20 slow, 38 fast). So with
   the stick at FLY_FAST_STICK or more the mod moves a slow start on to the fast one. Both are read from the species' own hover. */
/* A motion's transition (3.0.0 laid it out anew): the command it waits for, that command's argument, the motion it leads to */
typedef struct { uint16_t cmd, to; uint8_t arg; } Transition;
CAVE2_FN static int transition(uint64_t tr, Transition *t) {
    t->cmd = 0;
    return tr && rd(tr + TR_CMD, &t->cmd, GAME_300 ? 2 : 1) && rd(tr + TR_ARG, &t->arg, 1) && r16(tr + TR_TARGET, &t->to);
}
#define CMD_MOVE 0x0B   /* argument 9 slow, 8 fast */
#define FLY_FAST_STICK 0.9f
static uint64_t g_fs_hover, g_fs_slow, g_fs_fast;   /* kept only once both are found (a motion set's memory can be reused) */
CAVE2_FN static void fly_starts(uint64_t recs, uint32_t count, uint64_t hover) {
    if (hover == g_fs_hover && g_fs_slow && g_fs_fast) return;
    g_fs_hover = hover, g_fs_slow = g_fs_fast = 0;
    uint64_t tbl = r64(hover + 0x68);
    uint16_t first = 0, n = 0;
    if (!tbl || !r16(hover + 0x70, &first) || !r16(hover + 0x72, &n) || n > 32) return;
    for (uint32_t k = first; k < (uint32_t)first + n; k++) {
        Transition t;
        if (!transition(r64(tbl + 8 * k), &t) || t.to >= count || t.cmd != CMD_MOVE) continue;
        if (t.arg == 9 && !g_fs_slow) g_fs_slow = r64(recs + 8 * t.to);
        if (t.arg == 8 && !g_fs_fast) g_fs_fast = r64(recs + 8 * t.to);
    }
}
static int stick_far(float part) {
    float lim = part * 32767.0f;
    return (float)g_lx * g_lx + (float)g_ly * g_ly >= lim * lim;
}
/* Swimming forward (1.7.1): the same as flying. From the swim idle (as Cramorant motion 9; also the water entry 63) the move command
   0x0B starts a slow swim (9: motion 26, which goes on to the slow loop 30) or a fast one (8: 44, then 48), and the slow start has
   no way to the fast swim: a light tilt then the stick pushed further swam slowly for a second (user, 2026-11-25). Swim idles
   differ by species, so a swimming motion (info kind 0x20) whose own transitions hold both starts is taken as the idle when the
   player is in it (every swim passes through one), and a slow start with the stick far out is moved on to the fast start. */
#define INFO_SWIMMING 0x20
static int motion_kind(uint64_t rec, uint8_t *kind);   /* below */
static uint64_t g_ss_set, g_ss_idle, g_ss_slow, g_ss_fast;
static int g_ss_scanned;
/* The slow and fast starts in a motion's own transitions (move command 0x0B, 9 / 8): 1 when it has both (a swim idle) */
CAVE2_FN static int swim_starts(uint64_t rec, uint64_t recs, uint32_t count, uint64_t *slow, uint64_t *fast) {
    uint64_t tbl = r64(rec + 0x68);
    uint16_t first = 0, n = 0;
    uint8_t kind = 0;
    *slow = *fast = 0;
    if (!tbl || !motion_kind(rec, &kind) || kind != INFO_SWIMMING || !r16(rec + 0x70, &first) || !r16(rec + 0x72, &n) || n > 32) return 0;
    for (uint32_t k = first; k < (uint32_t)first + n; k++) {
        Transition t;
        uint8_t tk = 0;
        if (!transition(r64(tbl + 8 * k), &t) || t.to >= count || t.cmd != CMD_MOVE) continue;
        /* 1.7.18 test 3 (live, 2026-12-05): Totodile's moving swims (32 and 36, its swim into a wall) have 0x0B 9 / 8 to the WALK
           and RUN on land (13, 26: out of the water), so a moving swim was taken for the swim idle, which has no jump: R did nothing
           until the player stopped and the real idle (8) came back. The slow and fast starts must be swims. */
        if (!motion_kind(r64(recs + 8ull * t.to), &tk) || tk != INFO_SWIMMING) continue;
        if (t.arg == 9 && !*slow) *slow = r64(recs + 8 * t.to);
        if (t.arg == 8 && !*fast) *fast = r64(recs + 8 * t.to);
    }
    return *slow && *fast;
}

/* Diving (1.7.1). Swimming, the game keeps a Pokemon at the surface, but the vertical speed (E_VY) still moves it, and once it stops
   being written the game floats it back up by itself (tried live 2026-11-25 as Cramorant: down 2.3 blocks at about 160 cm/s, back to
   the surface on letting go). So, like flying: ZL dives and ZR rises under the surface, with the flying ramps; at the surface ZR keeps
   what it does there (a flyer takes off, another uses its ability). The surface is where the game holds the player when nothing is
   pressed (g_sw_rest: the height on entering the water, then wherever it settles). Flying down into the water (ZL held, the feet in
   it: P+0x245E bit 1) used to go on in the flying animation under water: a Pokemon with a swim idle is put into it there. */
#define SWIM_TOP_CMS   240.0f
#define SWIM_UNDER_CM  10.0f     /* deeper than this under the surface: ZR rises instead of taking off or the ability */
/* 1.7.3: swimming that starts under water. Turning into a swimmer under water (from a Pokemon that cannot swim, standing on the
   bottom, or from Ditto) puts the player straight into the swim idle where it is, and the game does not float it up from there
   (recorded live 2026-11-28, re/live/swimrec2_out.txt: form 356 at the bottom, y 2500 for 45 s). The surface used to be the
   height where the swim started, so ZR never rose and ZL met the floor. Now the surface is known only when the swim starts near
   where the feet went into the water (g_sw_top, seen as it happened), or it is kept from a swim before a transform in the water;
   otherwise ZR rises until the player stops rising or comes out of the water, and that is the surface. */
#define SWIM_NEAR_TOP_CM 200.0f  /* a swim starting this close under the height where the feet went in starts at the surface */
#define SWIM_FIND_CM   3000.0f   /* no idea of the surface: ZR may rise this far while looking for it */
#define SWIM_STALL_MS  300       /* rising this long by less than SWIM_STALL_CM: the game holds the player there (the surface) */
#define SWIM_STALL_CM  3.0f
/* 1.7.5: a flyer turned into under water (Cramorant, the default) is put into its hover there, and ZL in the hover in water is the
   "flown down into the water" case: 1.7.3 took the height there for the surface, so under water ZR never rose again (and at the
   bottom ZL could not go lower). Now that case keeps a known surface, takes the height only close under where the feet went in,
   and otherwise looks for the surface as a swim started under water does. And the surface follows the player down when it stays
   still (the game's own surface hold settling) only in a swim that started at the surface, by up to SWIM_SETTLE_CM: started under
   water, the game does not float the player, so it stays wherever it stops. */
#define SWIM_SETTLE_CM 150.0f
/* 1.7.6: the water itself. 1.7.3-1.7.5 only guessed where the surface is, and a wrong guess was a ceiling under water: Link Play test
   2026-11-29 (1.7.4, video + log): Cramorant hovering on the bottom, ZL there took 5574 for the surface, the transform into Crawdaunt
   kept it, and Crawdaunt rose 3 m from 5263 and stopped far under the real surface, ZR then giving "Crawdaunt has no ability". A
   stall under a roof or a feet-in-water flag cleared next to an underwater house (the host's "came out of the water" at 4945, then
   swimming at 5122) could do the same. Now the world's blocks say where the water ends: the cells above the player (main+0x20C6C0's
   layout: [WORLD]+0x6000030 u16 chunk map 64 x 64, slot > 0xFF none; [WORLD]+0x6000018 the cells, 0x20000 3-byte cells per slot,
   index y << 10 | (z & 31) << 5 | (x & 31), block id = low 11 bits, a liquid's fill level (31 full) in bits 11-15). Going up from
   the player's cell to the first air cell, the top of the highest liquid cell is the water's top (blocks and objects in between, a
   roof, a decoration, are passed). Real islands (test saves): the sea is seawater 389 under a surface layer 349 at fill 18, lakes
   383 / 389 at fill 31, air above. More than SWIM_BAND_CM under that top, ZR always rises and no surface is taken there; within the
   band the game's hold (swimmers float about 80-150 cm under the top) is still found by the rules above. The cells unreadable (or
   no liquid in them): the old guesses. */
#define W_CHUNKS      0x6000030ull
#define W_CELLS       0x6000018ull
#define SWIM_BAND_CM  250.0f     /* deeper than this under the water's top: under water for sure */
#define WATER_SCAN    48         /* cells looked at above the player */
static float g_sw_vy, g_sw_rest, g_sw_last_y, g_sw_top, g_sw_rise_y, g_sw_water;
static int g_sw_in, g_sw_known, g_sw_top_ok, g_sw_dry, g_sw_at_top, g_sw_deep, g_sw_rising;
static uint32_t g_sw_pad;   /* ZL / ZR as last seen in the water (a new press is logged) */
static uint64_t g_sw_us, g_sw_still_since, g_sw_rise_since, g_sw_pad_logged, g_sw_deep_at;
static void swim_forget(void) { g_sw_in = g_sw_known = g_sw_top_ok = g_sw_dry = g_sw_at_top = g_sw_deep = g_sw_rising = 0, g_sw_vy = 0, g_sw_pad = 0; }   /* swim_tick does not watch */
static int water_id(uint16_t id) { return id == 283 || id == 349 || id == 383 || id == 384 || id == 388 || id == 389; }   /* not lava 386 */
/* The top of the water over a position (cm), 0 when the cells hold no liquid there or cannot be read */
CAVE2_FN static float water_top(float px, float py, float pz) {
    uint64_t world = r64(MAIN + WORLD), map = world ? r64(world + W_CHUNKS) : 0, cells = world ? r64(world + W_CELLS) : 0;
    float fx = (px + 102400.0f) / 100.0f, fz = (pz + 102400.0f) / 100.0f, fy = py / 100.0f, top = 0.0f;
    if (!map || !cells || fx < 0.0f || fx >= 2048.0f || fz < 0.0f || fz >= 2048.0f || fy < 0.0f || fy >= 128.0f) return 0.0f;
    int x = (int)fx, z = (int)fz, y0 = (int)fy;
    uint16_t slot = 0xFFFF;
    if (!r16(map + 2ull * (uint64_t)((x >> 5) + (z >> 5) * 64), &slot) || slot > 0xFF) return 0.0f;
    uint64_t col = cells + (uint64_t)slot * 0x60000ull + 3ull * (uint64_t)(((z & 31) << 5) | (x & 31));
    for (int y = y0; y < 128 && y < y0 + WATER_SCAN; y++) {
        uint8_t c[3] = {0};
        if (!rd(col + 3ull * ((uint64_t)y << 10), c, 3)) return 0.0f;
        uint32_t v = (uint32_t)c[0] | (uint32_t)c[1] << 8, lvl = (v >> 11) & 0x1F;
        uint16_t id = (uint16_t)(v & 0x7FF);
        if (water_id(id)) top = (float)y * 100.0f + (float)(lvl ? lvl : 31) * 100.0f / 31.0f;
        else if (!id) break;   /* air: over the water */
    }
    return top;
}
static int swim_under(void) {   /* swimming below the surface: ZR is the rise there */
    uint64_t t = r64(MAIN + ENTITY_TABLE), E = t ? r64(t + 0x58) : 0;
    float y = 0;
    uint8_t kind = 0;
    return g_sw_in && E && motion_kind(r64(E + E_MOTION), &kind) && kind == INFO_SWIMMING && rd(E + E_Y, &y, 4) &&
           (g_sw_deep || y < g_sw_rest - SWIM_UNDER_CM);
}
static int water_deep(void) { return g_sw_deep && now_ms() - g_sw_deep_at < 300; }   /* deep under water just now, in any motion */
CAVE2_FN static void swim_found(float y, const char *how) {
    g_sw_rest = y, g_sw_known = 1, g_sw_rise_since = 0;
    mt_logf(H, M, MT_LOG_INFO, "swimming: the surface is at %.0f (%s)", y, how);
}
/* A swim starts at y (walked or fallen in, turned into a swimmer, or flown down into the water): where is the surface? */
CAVE2_FN static void swim_begin(float y, int wet, uint64_t now, const char *how) {
    float w = g_sw_water;   /* the water's top here (swim_tick), 0 unknown */
    g_sw_in = 1, g_sw_last_y = y, g_sw_still_since = now, g_sw_vy = 0, g_sw_rise_since = 0, g_sw_rising = 0;
    if (g_sw_known && (wet || w > 0.0f)) {   /* kept from a swim before a transform in the water */
        g_sw_at_top = y >= g_sw_rest - 30.0f;
        mt_logf(H, M, MT_LOG_INFO, "%s at %.0f: the surface is still %.0f", how, y, g_sw_rest);
    } else if (g_sw_top_ok && y > g_sw_top - SWIM_NEAR_TOP_CM && (w <= 0.0f || y >= w - SWIM_BAND_CM)) {   /* close under where the feet went in */
        g_sw_rest = y, g_sw_known = 1, g_sw_at_top = 1;
        mt_logf(H, M, MT_LOG_INFO, "%s at %.0f: the surface", how, y);
    } else if (w > 0.0f) {   /* under water, and the water's top is known: ZR rises up to the game's hold under it */
        g_sw_known = 0, g_sw_at_top = 0, g_sw_rest = w;
        mt_logf(H, M, MT_LOG_INFO, "%s under water at %.0f (the water's top is at %.0f): ZR rises to the surface", how, y, w);
    } else {
        g_sw_known = 0, g_sw_at_top = 0, g_sw_rest = g_sw_top_ok ? g_sw_top : y + SWIM_FIND_CM;
        mt_logf(H, M, MT_LOG_INFO, "%s under water at %.0f (%s): ZR rises to find the surface", how, y,
                g_sw_top_ok ? "the water came in higher up" : "where it came in is not known");
    }
}
#define SWIM_JUMP_CMD    0x15
#define SWIM_JUMP_VY     8.41f   /* raw E_VY the game gives the swim idle's jump (recorded live, Cramorant 2026-12-01) */
static int g_sw_r_was;
static uint64_t motion_cmd_target(uint64_t rec, uint8_t cmd, uint64_t recs, uint32_t count);
/* 1.7.11: the swim jump as high as the jump on land. The game gives the swim idle's jump vertical speed 8.41 (about 52 cm up from
   the swim, Cramorant recorded 2026-12-01: still 35 cm under the water's top), the jump on land 13.17 (about 110 cm). Pokemon that
   swim lower in the water (Feebas about 30 cm lower than Cramorant) could not reach a shore. The first frame the swim jump is seen,
   its speed becomes what it would be had it started at 13.17 (gravity takes the same off both). */
#define LAND_JUMP_VY     13.17f  /* raw E_VY the game gives the jump on land (recorded live, Cramorant 2026-12-01) */
static int g_sj_done;
CAVE2_FN static void swim_jump_boost(uint64_t E, uint64_t cur, uint64_t recs, uint32_t count, uint8_t kind) {
    if (kind == INFO_SWIMMING) { g_sj_done = 0; return; }
    if (g_sj_done || !g_ss_idle || cur != motion_cmd_target(g_ss_idle, SWIM_JUMP_CMD, recs, count)) return;
    g_sj_done = 1;
    float vy = 0;
    if (!rd(E + E_VY, &vy, 4) || vy <= 0.0f || vy > SWIM_JUMP_VY + 0.5f) return;
    wf(E + E_VY, vy + (LAND_JUMP_VY - SWIM_JUMP_VY));
    mt_logf(H, M, MT_LOG_INFO, "swimming: the jump out of the water as high as on land (speed %.2f -> %.2f)", vy,
            vy + (LAND_JUMP_VY - SWIM_JUMP_VY));
}
static uint64_t motion_cmd_target(uint64_t rec, uint8_t cmd, uint64_t recs, uint32_t count) {   /* the motion a command leads to */
    uint64_t tbl = rec ? r64(rec + 0x68) : 0;
    uint16_t first = 0, n = 0;
    if (!tbl || !r16(rec + 0x70, &first) || !r16(rec + 0x72, &n) || n > 48) return 0;
    for (uint32_t k = first; k < (uint32_t)first + n; k++) {
        Transition t;
        if (transition(r64(tbl + 8 * k), &t) && t.cmd == cmd && t.to < count) return r64(recs + 8ull * t.to);
    }
    return 0;
}
/* 1.7.18: R while swimming forward did nothing until the player stopped (user video + log 2026-12-05, Totodile). The surface the mod
   keeps (g_sw_rest) is where the player floats while still (Totodile 3056-3062 under a water top of 3158), and its moving swims ride
   lower (3036-3050): 1.7.9 took the press only within SWIM_UNDER_CM (10 cm) of that surface, so most presses while moving were
   taken for "under water" and dropped. The jump now goes within SWIM_JUMP_UNDER_CM of it (a ZL dive passes that in a quarter of a
   second); a press refused there is logged (once a second). */
#define SWIM_JUMP_UNDER_CM 60.0f
/* 1.7.18 test 2 (live, 2026-12-05, Totodile at 3056 under a water top of 3158): after a jump the swim restarts with the surface not
   known ("swimming under water ... ZR rises to the surface": the feet-in edge comes a frame after the swim motion), and while it is
   not known every forward jump was refused. The water's top from the world's cells does not depend on that: swimmers float 70-115 cm
   under it, so within SWIM_JUMP_TOP_CM of it the jump goes too. */
#define SWIM_JUMP_TOP_CM   160.0f
static uint64_t g_sj_refused_at;
CAVE3_FN static int swim_jump_near_top(float y) {
    if (g_sw_known && y >= g_sw_rest - SWIM_JUMP_UNDER_CM) return 1;
    if (g_sw_water > 0.0f && y >= g_sw_water - SWIM_JUMP_TOP_CM) return 1;
#ifndef PAP_SWITCH
    uint64_t now = now_ms();
    if (now - g_sj_refused_at >= 1000) {
        g_sj_refused_at = now;
        mt_logf(H, M, MT_LOG_INFO, "swimming: R at %.0f: under water (the surface %.0f, %s; the water's top %.0f): no jump", y, g_sw_rest,
                g_sw_known ? "known" : "looking for it", g_sw_water);
    }
#endif
    return 0;
}
static int motion_has_cmd(uint64_t rec, uint8_t cmd) {   /* a transition of this motion takes this command (+0x22) */
    uint64_t tbl = rec ? r64(rec + 0x68) : 0;
    uint16_t first = 0, n = 0;
    if (!tbl || !r16(rec + 0x70, &first) || !r16(rec + 0x72, &n) || n > 48) return 0;
    for (uint32_t k = first; k < (uint32_t)first + n; k++) {
        Transition t;
        if (transition(r64(tbl + 8 * k), &t) && t.cmd == cmd) return 1;
    }
    return 0;
}
static void swim_tick(uint64_t P) {   /* cave 1 since 1.7.7 (cave 2 full) */
    uint64_t t = r64(MAIN + ENTITY_TABLE), E = t ? r64(t + 0x58) : 0, set = E ? r64(E + E_MSET) : 0;
    uint64_t recs = set ? r64(set + 0xC8) : 0, cur = E ? r64(E + E_MOTION) : 0, slow, fast, us = now_us(), now = now_ms();
    uint32_t count = 0, b = g_prev_buttons;
    uint8_t kind = 0, water = 0;
    float y = 0, dt = g_sw_us && us > g_sw_us ? (float)(us - g_sw_us) / 1e6f : 0.0f;
    if (dt > 0.05f) dt = 0.05f;
    g_sw_us = us;
    if (set != g_ss_set) g_ss_set = set, g_ss_idle = g_ss_slow = g_ss_fast = 0, g_ss_scanned = 0;   /* another form (or a reused set) */
    if (!recs || !cur || !rd(set + 0xD0, &count, 4) || !motion_kind(cur, &kind) || !rd(E + E_Y, &y, 4)) return;
    swim_jump_boost(E, cur, recs, count, kind);
    int wet = rd(P + P_WATER, &water, 1) && (water & 2);
    float px = 0, pz = 0, w;
    rd(E + E_Y - 4, &px, 4), rd(E + E_Y + 4, &pz, 4);
    w = g_sw_water = water_top(px, y, pz);   /* the water's top over the player, from the world's cells */
    g_sw_deep = w > 0.0f && y < w - SWIM_BAND_CM;
    if (g_sw_deep) g_sw_deep_at = now;
    if (!wet && !g_sw_deep) {
        g_sw_dry = 1, g_sw_top_ok = 0;
        if (kind != INFO_SWIMMING) g_sw_known = 0;
    } else if (wet && g_sw_dry) g_sw_dry = 0, g_sw_top_ok = 1, g_sw_top = y;   /* the feet just went in: the water is up to about here */
    int zl = (b & MT_PAD_ZL) != 0, zr = (b & MT_PAD_ZR) != 0, r_press = (b & MT_PAD_R) && !g_sw_r_was;
    g_sw_r_was = (b & MT_PAD_R) != 0;   /* also out of the swim: R held into the water is no press */
    int combo = (b & (MT_PAD_LEFT | MT_PAD_UP | MT_PAD_RIGHT | MT_PAD_DOWN | MT_PAD_LSTICK | MT_PAD_RSTICK)) != 0;
    uint32_t pad = b & (MT_PAD_ZL | MT_PAD_ZR), pressed = pad & ~g_sw_pad;
    g_sw_pad = wet || w > 0.0f ? pad : 0;
    if ((wet || w > 0.0f) && pressed && !combo && now - g_sw_pad_logged >= 2000) {   /* what ZL / ZR meet in the water (for a log of a miss) */
        g_sw_pad_logged = now;
        mt_logf(H, M, MT_LOG_INFO, "in the water: %s at %.0f, motion kind 0x%02x, %s, surface %.0f (%s), the water's top %.0f%s",
                pressed & MT_PAD_ZR ? "ZR" : "ZL", y, kind, g_sw_in ? "swimming" : "not swimming", g_sw_rest,
                g_sw_known ? "known" : "looking for it", w, g_sw_deep ? " (deep: ZR rises)" : "");
    }
    if (g_sw_known && w > 0.0f && (g_sw_rest < w - SWIM_BAND_CM || g_sw_rest > w + 20.0f)) {   /* not this water's surface */
        mt_logf(H, M, MT_LOG_INFO, "swimming at %.0f: %.0f is not the surface of this water (its top is at %.0f): looking again", y, g_sw_rest, w);
        g_sw_known = 0, g_sw_at_top = 0, g_sw_rest = w, g_sw_rise_since = 0;
    }
    if (kind == INFO_FLYING && zl && !zr && !combo && (wet || g_sw_deep)) {   /* flown down into the water (or ZL in the hover under water) */
        if (!g_ss_idle && !g_ss_scanned) {   /* once per form: the species' swim idle, if it swims */
            g_ss_scanned = 1;
            for (uint32_t i = 0; i < count && i < 400 && !g_ss_idle; i++) {
                uint64_t r = r64(recs + 8 * i);
                if (r && swim_starts(r, recs, count, &slow, &fast)) g_ss_idle = r, g_ss_slow = slow, g_ss_fast = fast;
            }
        }
        if (g_ss_idle) {
            w64(E + E_MOTION, g_ss_idle);
            swim_begin(y, wet, now, "flew into the water, swimming");
        }
        return;
    }
    if (kind != INFO_SWIMMING) {   /* out of the swim; a known surface stays known while the feet stay in (a transform) */
        /* 1.7.6: rising near the water's top, and the game took the player out of the swim (the host's Feebas, Link Play test
           2026-11-29: the swim restarted 11 times at 5755-5765 while ZR rose, so the stall was never seen): its surface hold */
        if (g_sw_in && g_sw_rising && !g_sw_known && !g_sw_deep && zr && !zl && !combo && (wet || w > 0.0f))
            swim_found(g_sw_last_y, "the game ended the swim there");
        g_sw_in = 0, g_sw_vy = 0, g_sw_rising = 0;
        return;
    }
    if (!g_sw_in) swim_begin(y, wet, now, "swimming");   /* into the water */
    /* fast swim: a slow start with the stick far out */
    if (cur != g_ss_idle && cur != g_ss_slow && cur != g_ss_fast) {
        if (swim_starts(cur, recs, count, &slow, &fast)) g_ss_idle = cur, g_ss_slow = slow, g_ss_fast = fast;
    } else if (cur == g_ss_slow && g_ss_fast && stick_far(FLY_FAST_STICK)) w64(E + E_MOTION, g_ss_fast);
    /* 1.7.9: jumping while swimming forward. Only the swim idle has the jump (transition command 0x15: Cramorant 9 -> 61, a kind 0x02
       motion the game starts with vertical speed 8.41); the moving swims (26..30, 44..48) have none, so R did nothing until the player
       stopped (user, 2026-12-01). Putting the player into the idle on the press worked from outside the game (re/live/swimjump.py)
       but not from here: the game has read the press before this tick, so it was gone. So a new R press at the surface in a swim
       without the jump starts the idle's jump itself: its target motion and the speed the game gives it. */
    if (r_press && !zl && !combo && g_ss_idle && !g_sw_deep && !motion_has_cmd(cur, SWIM_JUMP_CMD) && swim_jump_near_top(y)) {
        uint64_t jump = motion_cmd_target(g_ss_idle, SWIM_JUMP_CMD, recs, count);
        if (jump) {
            uint32_t jid = 0;
            rd(jump, &jid, 4);
            w64(E + E_MOTION, jump), wf(E + E_VY, LAND_JUMP_VY);   /* 1.7.11: as high as on land (swim_jump_boost) */
            g_sw_vy = 0, g_sj_done = 1;
            mt_logf(H, M, MT_LOG_INFO, "swimming: R while moving: the swim idle's jump (motion %u)", jid);
            return;
        }
    }
    /* diving and rising */
    if (!g_sw_known && !wet && !g_sw_deep) swim_found(y, "came out of the water");
    int dir = combo ? 0 : zl && !zr ? -1 : zr && !zl && (g_sw_deep || y < g_sw_rest - SWIM_UNDER_CM) ? 1 : 0;
    float was = g_sw_vy, top = SWIM_TOP_CMS;
    if (dir) g_sw_vy = approach(g_sw_vy * dir < 0 ? 0 : g_sw_vy, dir * top, top / FLY_RAMP_S * dt);
    else g_sw_vy = approach(g_sw_vy, 0, top / FLY_BRAKE_S * dt);
    if (dir > 0 && y + g_sw_vy * dt >= g_sw_rest) {   /* no rising out of the water: the game holds the surface */
        g_sw_vy = 0;
        if (!g_sw_known) swim_found(y, "as high as the water goes");
    }
    if (!g_sw_known && !g_sw_deep && dir > 0 && g_sw_vy >= top / 4) {   /* looking for the surface: rising, but held? */
        if (!g_sw_rise_since || y > g_sw_rise_y + SWIM_STALL_CM) g_sw_rise_since = now, g_sw_rise_y = y;
        else if (now - g_sw_rise_since >= SWIM_STALL_MS) swim_found(y, "rising stopped there"), g_sw_vy = 0;
    } else g_sw_rise_since = 0;
    if (g_sw_vy != 0.0f || was != 0.0f) wf(E + E_VY, g_sw_vy / g_fly_unit);
    g_sw_rising = dir > 0 && g_sw_vy > 0.0f;
    /* the surface: where the player stays once nothing moves it for half a second (not while it is not known: that is the bottom,
       unless it is close under where the water came in) */
    float d = y - g_sw_last_y;
    if (d < 0) d = -d;
    if (dir || g_sw_vy != 0.0f || d >= 1.0f) g_sw_still_since = now, g_sw_last_y = y;
    else if (now - g_sw_still_since >= 500) {
        if (g_sw_known && (y > g_sw_rest || (g_sw_at_top && y > g_sw_rest - SWIM_SETTLE_CM))) g_sw_rest = y;
        else if (!g_sw_known && !g_sw_deep && g_sw_top_ok && y > g_sw_top - SWIM_NEAR_TOP_CM)
            swim_found(y, "settled close under where the water came in"), g_sw_at_top = 1;
    }
}

/* 1.7.16: the take-off's flying animation at once. Writing the hover record (E_MOTION) changes what the game does (no gravity, the
   speed moves the player) but not the animation playing: the clip changes only when the one playing ends. Taking off from the swim
   idle at the surface, or from the idle after placing an item, the player rose in the standing pose for up to a second or two
   (tester clip 2026-12-03, Cramorant). FUN_6D6708 is the game's own motion change, what the motion player (main+0x6D0858) and the
   transitions end in: (motion part E+0x1B0, w1 the record's info +0x24 = the key of the set's table +0xD4, w2 0 = blend in), and
   it starts the clip with the record. The key is checked against the table first; when the call changes nothing, the old write. */
#define E_MOTION_PART  0x1B0
CAVE3_FN static void play_motion(uint64_t E, uint64_t rec, uint32_t pos) {
    uint64_t set = r64(E + E_MSET), info = rec ? r64(rec + 8) : 0;
    uint16_t key = 0xFFFF, at = 0xFFFF;
    if (set && info && r16(info + INFO_KEY, &key) && key < 2000 && r16(set + 0xD4 + 2ull * key, &at) && at == pos) {
        MtCall c;
        memset(&c, 0, sizeof c);
        c.x[0] = E + E_MOTION_PART, c.x[1] = key;
        if (H->call_guest(MAIN + FN_PLAY_MOTION, &c) == MT_OK && r64(E + E_MOTION) == rec) return;
    }
    w64(E + E_MOTION, rec);
}

static void fly(uint64_t P) {
    (void)P;
    /* The emulator version saw the buttons about 12 times a second; here they are read every frame, so a few frames of
       both triggers down while changing direction, or of ZR alone while letting go after a drop, must not count as a drop
       or a take-off: a drop needs both held for DROP_HOLD_MS, and after a drop or a landing only a new press of ZR
       takes off. */
    uint64_t now = now_ms(), us = now_us();
    uint32_t b = g_prev_buttons;
    int zr = (b & MT_PAD_ZR) != 0, zl = (b & MT_PAD_ZL) != 0, zr_pressed = zr && !g_zr_was, descending = 0;
    uint64_t t, E, set, recs, hover, info, cur, ci, idle;
    uint32_t count = 0;
    uint8_t kind = 0, motion = 0;
    float y = 0, d, dt = g_fly_us && us > g_fly_us ? (float)(us - g_fly_us) / 1e6f : 0.0f, wrote = g_fly_wrote, last_y = g_fly_y;
    int timed = dt >= 0.002f && dt <= 0.05f;   /* a normal frame, not the first one or one after a pause */
    if (dt < 0.001f) dt = 0.001f;
    if (dt > 0.05f) dt = 0.05f;
    g_fly_us = us, g_fly_wrote = 0;
    g_zr_was = zr;
    if (!zr) g_takeoff = 0;
    else if (zr_pressed && !zl) g_takeoff = 1;
    if (!(zr && zl)) g_both_since = 0;

    t = r64(MAIN + ENTITY_TABLE), E = t ? r64(t + 0x58) : 0;
    set = E ? r64(E + E_MSET) : 0;
    if (!set || !rd(set + 0xD0, &count, 4) || count < MOTION_HOVER + 1) goto still;
    recs = r64(set + 0xC8), hover = recs ? r64(recs + 8 * MOTION_HOVER) : 0, info = hover ? r64(hover + 8) : 0;
    if (!info || !rd(info, &kind, 1) || kind != INFO_FLYING) goto still;   /* this species cannot fly */
    rd(E + E_Y, &y, 4);
    g_fly_y = y;
    if (g_hop_until) {   /* the landing hop: a moment up so the game plays its own fall and landing */
        if (now < g_hop_until) {
            wf(E + E_VY, FLY_HOP_CMS / g_fly_unit);
            goto still;
        }
        g_hop_until = 0;
    }
    if (b & (MT_PAD_LEFT | MT_PAD_UP | MT_PAD_RIGHT | MT_PAD_DOWN | MT_PAD_LSTICK | MT_PAD_RSTICK)) {
        g_both_since = 0;
        goto still;
    }
    cur = r64(E + E_MOTION), ci = cur ? r64(cur + 8) : 0, idle = r64(recs + 8 * MOTION_IDLE);
    if (!ci || !rd(ci, &motion, 1)) goto still;
    if (motion != INFO_FLYING) {   /* on foot or falling: ZR pressed (not just still held) takes off */
        /* under water ZR rises (swim_tick); 1.7.14: also mid-jump under water (motion kind 0x02, not swimming), which took off
           into the flying pose there (tester report 2026-12-03) */
        if (g_takeoff && !zl && !swim_under() && !water_deep()) play_motion(E, hover, MOTION_HOVER);
        goto still;
    }
    fly_starts(recs, count, hover);
    if (cur == g_fs_slow && g_fs_fast && stick_far(FLY_FAST_STICK)) w64(E + E_MOTION, g_fs_fast);
    if (timed) fly_measure(wrote, y - last_y, dt);
    if (zr && zl) {   /* drop, once both are really held; until then slow to a hover */
        if (!g_both_since) g_both_since = now;
        if (now - g_both_since >= DROP_HOLD_MS && idle) {
            w64(E + E_MOTION, idle);
            g_takeoff = 0;
            g_both_since = 0;
            goto still;
        }
    }
    float was = g_fly_vy;
    fly_speed(zr && !zl ? 1 : zl && !zr ? -1 : 0, dt);
    if (g_fly_vy != 0.0f || was != 0.0f) {   /* moving, or just stopped: once more, so the hover holds the height */
        g_fly_wrote = g_fly_vy / g_fly_unit;
        wf(E + E_VY, g_fly_wrote);
    }
    if (!zl || zr) goto out;
    descending = 1;   /* descending: land once standing on something */
    d = y - g_ref_y;
    if (d < 0) d = -d;
    if (!g_descending || d >= 1.0f) {
        g_ref_y = y;
        g_still_since = now;
    } else if (now - g_still_since >= LAND_STILL_MS && idle) {
        w64(E + E_MOTION, idle);
        g_hop_until = now + HOP_MS;
        g_takeoff = 0;
        descending = 0;
        g_fly_vy = 0, g_fly_wrote = 0;
    }
    goto out;
still:   /* not flying (or not under the mod's control): no speed carried into the next flight */
    g_fly_vy = 0, g_fly_wrote = 0;
out:
    g_descending = descending;
}

/* ---------------------------------------------------------------- abilities (1.3)
 * The residents' specialties are actions (Burn 700, Water 703, Grow 706) whose handlers apply the effect for residents only: the
 * handler's execute call checks that its owner is one (vfunc 0x1D8), and the game fires it only for characters that are not the
 * player (main+0x584AE0). Asked for by the player, the same action plays the species' animation and nothing else. So the ability
 * plays that animation and, a moment later, calls the effect itself on the cell in front of the player, found the way the game finds
 * the target of the player's own moves (main+0x2E19A0: the cell the player stands in, one step in the direction it faces):
 *   Grow   FN_GROW(farm, &cell): every crop and growable plant in a plus shape around the cell grows a stage, each once (the game
 *          marks it), as when a resident uses Grow
 *   Burn   FN_OBJECT_ACT(objects, &a resident's id, cell, 120): the object placed at the cell reacts to being burnt, as by a
 *          resident's Burn. The burner must be one of the town's Pokemon: a campfire (main+0x7648EC) lights only for an id whose
 *          top nibble is 2 and puts itself out for a player's (1). The id of a resident of the same species is used, else any.
 *   Water  sludge not bubbled yet in reach (FN_HAS_LAYER finds block kind 8): Bubble, with its own animation (action 705's handler
 *          run with a town Pokemon as its owner: 13 cells around, as Piplup does on Bleak Beach); otherwise FN_WATER(&cell, ...),
 *          the Water Gun's hit: waters the soil, plants and basins there and washes bubbled sludge away
 *   Generate  FN_OBJECT_ACT(objects, &a resident's id, cell, 122): the light or machine placed there is powered (Mareep's 709)
 * Grow and Burn try the cell at the player's height, then one lower and one higher; Water the ground under it first. The test slot (below) runs single steps that a
 * script on the PC writes into the game's memory, to try cells and actions without a rebuild. */
#define ABILITY_EFFECT_MS   700   /* from the animation's start to the effect */
#define ABILITY_COOLDOWN_MS 600
/* Some specialty actions never finish on the player (Grow 706 stays "playing" for good: the end comes from the resident's job code),
   and while one is listed as playing the game refuses the next action, so the ability worked once until a jump cancelled it. So the
   action the ability started is ended with the game's own cancel once its effect is done: at once when the ability is used again,
   else ABILITY_END_MS after its start (longer than any specialty animation on the player, Water's 2.4 s the longest). */
#define ABILITY_END_MS     3000

typedef struct { int16_t x, y, z; int dir; float px, py, pz, yaw; } Target;
static int g_ab_phase;   /* 1: the animation plays, the effect comes at g_ab_at */
static int g_ab_kind;
static uint64_t g_ab_at, g_ab_ready_at;
static uint16_t g_ab_action;   /* the action the last use started, while the controller may still list it as playing (0: none) */
static uint64_t g_ab_started;
static Target g_ab_target;
static int g_ab_bubble;   /* Water: this use is a Bubble on sludge, not the Water Gun */

static float f32_at(const uint8_t *b) {
    union { uint8_t b[4]; float f; } u;
    for (int i = 0; i < 4; i++) u.b[i] = b[i];
    return u.f;
}
static int sane(float v) { return v == v && v < 1e7f && v > -1e7f; }
#ifdef PAP_SWITCH
#define tell(text) ((void)0)
#else
static void tell(const char *text) {
    if (atomic_load(&g_messages) && MT_HOST_HAS(H, notify) && H->notify) H->notify(M, text, 2.5);
}
#endif

/* The cell in front of the player, as main+0x2E19A0 finds it: position (vfunc 0x140) and yaw (vfunc 0x18) from the game, the
   cell = (x + 102400) / 100, y / 100, (z + 102400) / 100, plus one step in the facing quarter (0 = +z, 1 = +x, 2 = -z, 3 = -x). */
static int target_front(uint64_t P, Target *t) {
    static const int8_t DX[4] = {0, 1, 0, -1}, DZ[4] = {1, 0, -1, 0};
    MtCall c;
    uint64_t f = vfunc(P, VF_POSITION);
    memset(&c, 0, sizeof c);
    c.x[0] = P;
    if (!f || H->call_guest(f, &c) != MT_OK) return 0;
    float x = f32_at(c.v[0]), y = f32_at(c.v[0] + 4), z = f32_at(c.v[0] + 8);
    f = vfunc(P, VF_YAW);
    memset(&c, 0, sizeof c);
    c.x[0] = P;
    if (!f || H->call_guest(f, &c) != MT_OK) return 0;
    float yaw = f32_at(c.v[0]), a = yaw < 0 ? -yaw : yaw;
    if (!sane(x) || !sane(y) || !sane(z) || !sane(yaw) || y < 0) return 0;
    int dir = yaw >= 0.7853982f && yaw < 2.3561945f ? 1 : yaw > -2.3561945f && yaw <= -0.7853982f ? 3 : a >= 2.3561945f ? 2 : 0;
    t->dir = dir;
    t->x = (int16_t)((int)((x + 102400.0f) / 100.0f) + DX[dir]);
    t->y = (int16_t)(int)(y / 100.0f);
    t->z = (int16_t)((int)((z + 102400.0f) / 100.0f) + DZ[dir]);
    t->px = x, t->py = y, t->pz = z, t->yaw = yaw;
    return 1;
}

static uint16_t action_now(uint64_t P) {
    uint64_t ctl = r64(P + P_ACTIONS);
    uint16_t a = 0xFFFF;
    if (ctl) r16(ctl + A_CURRENT, &a);
    return a;
}
/* The game's own rule (main+0x27DA60): the player starts a new action while none plays, or an idle one (100, 101, 103, 318). */
static int action_free(uint16_t a) { return a == 0 || a == 100 || a == 101 || a == 103 || a == 318; }
static int request_action(uint64_t P, uint16_t id) {   /* 1 started, 0 refused, -1 the call failed */
    uint64_t f = vfunc(P, VF_REQUEST);
    MtCall c;
    memset(&c, 0, sizeof c);
    c.x[0] = P, c.x[1] = id, c.x[4] = 1;   /* (player, id, 0, 0, 1, 0, 0, 0), as the game's move start asks */
    if (!f || H->call_guest(f, &c) != MT_OK) return -1;
    return (int)(c.x[0] & 1);
}
/* Ends the action the ability started if the controller still lists it as playing: 1 ended, 0 nothing to end, -1 the call failed */
CAVE2_FN static int end_ability_action(uint64_t P, const char *why) {
    uint64_t ctl = r64(P + P_ACTIONS);
    uint16_t a = action_now(P), id = g_ab_action;
    MtCall c;
    g_ab_action = 0;
    if (!id || !ctl || a != id) return 0;
    memset(&c, 0, sizeof c);
    c.x[0] = ctl, c.x[1] = 1;
    if (H->call_guest(MAIN + FN_END_ACTION, &c) != MT_OK) {
        mt_logf(H, M, MT_LOG_WARN, "ability: ending action %u failed", id);
        return -1;
    }
    a = action_now(P);
    mt_logf(H, M, MT_LOG_INFO, "ability: action %u was still playing (%s): ended%s", id, why, a == id ? ", but it still plays" : "");
    return a == id ? -1 : 1;
}
CAVE2_FN static int grow_at(int16_t x, int16_t y, int16_t z) {   /* 1 something grew, 0 nothing did, -1 the call failed */
    uint64_t field = r64(MAIN + FIELD);
    int16_t cell[3] = {x, y, z};
    MtCall c;
    if (!field || H->mem_write(MAIN + SLOT + 0x30, cell, sizeof cell) != MT_OK) return -1;
    memset(&c, 0, sizeof c);
    c.x[0] = field + FARM, c.x[1] = MAIN + SLOT + 0x30;
    if (H->call_guest(MAIN + FN_GROW, &c) != MT_OK) return -1;
    return (int)(c.x[0] & 1);
}
/* A town Pokemon (id top nibble 2) to act as: the same species as the player's form when one lives here, else any. 0: none */
CAVE2_FN static uint64_t town_pokemon(uint16_t form) {
    uint64_t t = r64(MAIN + ENTITY_TABLE), any = 0;
    uint16_t id, sp;
    for (int i = 1; t && i < (int)ENTITIES; i++) {
        uint64_t e = r64(t + 0x58 + 8ull * i), o = e ? r64(e + 0x10) : 0;
        if (!o || !r16(o + P_ID, &id) || id >> 12 != RESIDENT_IDS || !r64(o + P_ACTIONS)) continue;
        if (r16(o + P_SPECIES, &sp) && sp == form) return o;
        if (!any) any = o;
    }
    return any;
}
CAVE2_FN static uint16_t burner_id(uint16_t form) {
    uint64_t o = town_pokemon(form);
    uint16_t id = 0;
    if (o) r16(o + P_ID, &id);
    return id;
}
/* The object placed at the cell reacts as to a resident's specialty: kind BURN_HANDLER burns it, POWER_HANDLER powers it */
CAVE2_FN static int burn_at(uint16_t by, int16_t x, int16_t y, int16_t z, uint32_t kind) {   /* 1 the object reacted, 0 not (or none), -1 failed */
    uint64_t objects = r64(MAIN + OBJECTS);
    MtCall c;
    if (!objects || !by || H->mem_write(MAIN + SLOT + 0x36, &by, 2) != MT_OK) return -1;
    memset(&c, 0, sizeof c);
    c.x[0] = objects, c.x[1] = MAIN + SLOT + 0x36, c.x[2] = (uint16_t)x, c.x[3] = (uint16_t)y, c.x[4] = (uint16_t)z, c.x[5] = kind & 0xFF;
    if (H->call_guest(MAIN + FN_OBJECT_ACT, &c) != MT_OK) return -1;
    return (int)(c.x[0] & 1);
}
CAVE2_FN static int water_at(uint64_t P, int16_t x, int16_t y, int16_t z) {   /* 1 something was watered, 0 not, -1 failed */
    int16_t cell[3] = {x, y, z};
    uint16_t id = 0;
    MtCall c;
    if (!r16(P + P_ID, &id) || H->mem_write(MAIN + SLOT + 0x30, cell, sizeof cell) != MT_OK) return -1;
    memset(&c, 0, sizeof c);
    c.x[0] = MAIN + SLOT + 0x30, c.x[1] = 1, c.x[2] = 1, c.x[3] = 0, c.x[4] = id, c.x[5] = 0;   /* as the Water Gun's hit, uncharged */
    if (H->call_guest(MAIN + FN_WATER, &c) != MT_OK) return -1;
    return (int)(c.x[0] & 1);
}
/* Water's Bubble (what Piplup does to the sludge on Bleak Beach): the resident handler's execute, with a town Pokemon's action
   controller as its owner (it checks for one) and the cell as the argument. It reports nothing back: 1 called, -1 failed. */
CAVE2_FN static int bubble_at(uint16_t form, int16_t x, int16_t y, int16_t z) {
    uint64_t o = town_pokemon(form), ctl = o ? r64(o + P_ACTIONS) : 0, gm = r64(MAIN + GAME_MGR), ht = gm ? r64(gm + GM_HANDLERS) : 0;
    uint64_t h = ht ? r64(ht + HANDLER_TABLE + 8ull * BUBBLE_HANDLER) : 0;
    uint32_t args[5] = {(uint16_t)x, (uint16_t)y, (uint16_t)z, 0, 4};   /* x, y, z, no request to complete, 4 values */
    MtCall c;
    if (!ctl || !h || H->mem_write(MAIN + SLOT + 0x40, args, sizeof args) != MT_OK) return -1;
    memset(&c, 0, sizeof c);
    c.x[0] = h, c.x[1] = ctl, c.x[2] = MAIN + SLOT + 0x40;
    return H->call_guest(MAIN + FN_BUBBLE, &c) == MT_OK ? 1 : -1;
}
/* 1 when sludge that has not been bubbled lies where a Bubble at the cell reaches: the cells with |dx| + |dz| < 3, at the cell's
   height and one lower (the area Bubble's handler works on). */
CAVE2_FN static int sludge_at(int16_t x, int16_t y, int16_t z) {
    uint64_t world = r64(MAIN + WORLD);
    uint8_t kind = SLUDGE;
    if (!world || H->mem_write(MAIN + SLOT + 0x38, &kind, 1) != MT_OK) return 0;
    for (int dy = -1; dy <= 0; dy++)
        for (int dx = -2; dx <= 2; dx++)
            for (int dz = -2; dz <= 2; dz++) {
                int16_t cell[3] = {(int16_t)(x + dx), (int16_t)(y + dy), (int16_t)(z + dz)};
                MtCall c;
                if ((dx < 0 ? -dx : dx) + (dz < 0 ? -dz : dz) > 2) continue;
                if (H->mem_write(MAIN + SLOT + 0x30, cell, sizeof cell) != MT_OK) return 0;
                memset(&c, 0, sizeof c);
                c.x[0] = world, c.x[1] = MAIN + SLOT + 0x38, c.x[2] = MAIN + SLOT + 0x30;
                if (H->call_guest(MAIN + FN_HAS_LAYER, &c) == MT_OK && (c.x[0] & 1)) return 1;
            }
    return 0;
}

/* Flying: the species has a hover motion; in flight: the current motion is a flying one (as fly() tells them) */
static int motion_kind(uint64_t rec, uint8_t *kind) {
    uint64_t info = rec ? r64(rec + 8) : 0;
    return info && rd(info, kind, 1);
}
static int can_fly(void) {
    uint64_t t = r64(MAIN + ENTITY_TABLE), E = t ? r64(t + 0x58) : 0, set = E ? r64(E + E_MSET) : 0, recs = set ? r64(set + 0xC8) : 0;
    uint32_t count = 0;
    uint8_t kind = 0;
    if (!recs || !rd(set + 0xD0, &count, 4) || count < MOTION_HOVER + 1) return 0;
    return motion_kind(r64(recs + 8 * MOTION_HOVER), &kind) && kind == INFO_FLYING;
}
static int in_flight(void) {
    uint64_t t = r64(MAIN + ENTITY_TABLE), E = t ? r64(t + 0x58) : 0;
    uint8_t kind = 0;
    return E && motion_kind(r64(E + E_MOTION), &kind) && kind == INFO_FLYING;
}

#ifndef PAP_SWITCH   /* the emulator build's caves are full */
/* 1.9.4: Pokemon move at 1.5 times their own speed and can sprint, at 2 times. Every form has its own walk and run speed in its
   definition; most Pokemon run below the human's 350 cm a second (Corsola 70), and a slow one stays slower than a fast one. The game
   copies the form's two speeds to the player at each form change (2.0.1 main+0x263B44, 3.0.0 main+0x289A2C) and reads them every frame.
   Sprinting: the human has a sprint motion, which moves faster. A Pokemon has none and never sprinted, so its run speed is raised while
   the sprint is on. It starts and ends as the human's (seen live 2026-12-13): a click of the left stick while moving starts it, another
   click or letting go of the stick ends it.
   Ditto's own forms (Surf, Rollout, Glide, Magnet Rise, the blob) are left as the game has them.
   On land only: swimming and flying keep the Pokemon's own. A speed that is neither the form's own nor the last one set here was changed by
   something else (another mod) and is left alone. */
#define SPEED_MOVE   1.5f   /* walking and running, times the form's own */
#define SPEED_SPRINT 2.0f
#define SPRINT_STICK 0.3f
#define HUMAN_UNDERWATER 0xD0   /* the list's "Ditto (human form, underwater sounds)" */
static int speed_is(float v, float w) { return v - w < 0.5f && w - v < 0.5f; }
static void speed_tick(uint64_t P) {
    static uint32_t was;
    static int sprint;
    static uint16_t of;         /* the form `own` was read for */
    static float own[2], set[2];   /* walk, run: the form's own, and the last ones written */
    uint32_t b = g_prev_buttons, click = b & ~was & MT_PAD_LSTICK;
    uint16_t cur = 0, form = atomic_load(&g_form);
    uint8_t kind = 0;
    float now[2], to[2];
    was = b;
    if (!form || !r16(P + P_FORM_NOW, &cur) || cur != form || game_form(cur) || cur == HUMAN_UNDERWATER) { sprint = 0; return; }
    if (cur != of) {
        uint64_t rec = def_record(cur), d = rec ? def_data(rec) : 0;
        if (!d || !rd(d + DEF_WALK, &own[0], 4) || !rd(d + DEF_RUN, &own[1], 4)) return;
        own[0] *= 100.0f, own[1] *= 100.0f, of = cur, set[0] = set[1] = -1.0f;
        mt_logf(H, M, MT_LOG_INFO, "speed: %s walks at %.0f and runs at %.0f, here at %.0f and %.0f", form_name(cur), own[0], own[1],
                own[0] * SPEED_MOVE, own[1] * SPEED_MOVE);
    }
    uint64_t t = r64(MAIN + ENTITY_TABLE), E = t ? r64(t + 0x58) : 0;
    int land = !E || !motion_kind(r64(E + E_MOTION), &kind) || (kind != INFO_SWIMMING && kind != INFO_FLYING);
    if (!land || g_menu || !stick_far(SPRINT_STICK)) sprint = 0;
    else if (click && !(b & MT_PAD_ZL)) sprint = !sprint;
    to[0] = own[0] * (land ? SPEED_MOVE : 1.0f), to[1] = own[1] * (!land ? 1.0f : sprint ? SPEED_SPRINT : SPEED_MOVE);
    if (!rd(P + P_WALK, now, 8)) return;
    for (int i = 0; i < 2; i++) {
        if (speed_is(now[i], to[i]) || !(speed_is(now[i], own[i]) || speed_is(now[i], set[i]))) continue;
        wf(P + P_WALK + 4 * i, to[i]), set[i] = to[i];
    }
}
#endif

/* 1.7.13: Water sprays all three heights. The Water Gun's hit (FUN_71003694C0) answers 1 for any cell once the waterer's id is
   known (it does not tell whether anything got wet), so stopping at the first cell watered only the ground below the cell in
   front: a burning item lying in front of the player (user report 2026-12-02, a Rainbow Feather on sand) was never reached. */
static void ability_effect(uint64_t P, int kind, const Target *t) {
    static const int DY[3] = {0, -1, 1}, DY_WATER[3] = {-1, 0, 1};
    static const char *const DONE[] = {"Grow: the plants grew", "Burn: it worked", "Water: watered", "Generate: powered"};
    static const char *const NONE[] = {"Grow: nothing in front of you to grow (or it grew already)", "Burn: nothing in front of you burns",
                                       "Water: sprayed (no soil or plants to water in front of you)", "Generate: nothing in front of you to power"};
    uint16_t form = atomic_load(&g_form), by = 0;
    int watered = 0;
    if (kind == AB_BURN || kind == AB_GENERATE) {
        by = burner_id(form);
        if (!by) {
            mt_logf(H, M, MT_LOG_INFO, "ability %s: no Pokemon lives in the town to act as", AB_NAMES[kind]);
            tell("This ability needs a Pokemon living in your town");
            return;
        }
    }
    for (int i = 0; i < 3; i++) {
        int16_t y = (int16_t)(t->y + (kind == AB_WATER ? DY_WATER[i] : DY[i]));
        int r = kind == AB_GROW ? grow_at(t->x, y, t->z)
              : kind == AB_BURN ? burn_at(by, t->x, y, t->z, BURN_HANDLER)
              : kind == AB_GENERATE ? burn_at(by, t->x, y, t->z, POWER_HANDLER) : water_at(P, t->x, y, t->z);
        if (r < 0) {
            mt_logf(H, M, MT_LOG_WARN, "ability %s: the game call failed", AB_NAMES[kind]);
            return;
        }
        if (r && kind == AB_WATER) {   /* 1.7.13: every height (see above) */
            watered++;
            continue;
        }
        if (r) {
            mt_logf(H, M, MT_LOG_INFO, "ability %s: worked at (%d, %d, %d)%s", AB_NAMES[kind], t->x, y, t->z, by ? " (as a town Pokemon)" : "");
            tell(DONE[kind]);
            return;
        }
    }
    if (watered) {
#ifndef PAP_SWITCH
        mt_logf(H, M, MT_LOG_INFO, "ability Water: sprayed (%d, %d to %d, %d)", t->x, t->y - 1, t->y + 1, t->z);
#endif
        tell(DONE[AB_WATER]);
        return;
    }
    mt_logf(H, M, MT_LOG_INFO, "ability %s: nothing at (%d, %d to %d, %d)", AB_NAMES[kind], t->x, t->y - 1, t->y + 1, t->z);
    tell(NONE[kind]);
}
/* Ends the game's human ZR action (interacting on, isDitto 0) so the ability can start: 1 ended */
static int end_human_zr(uint64_t P) {
    uint64_t ctl = r64(P + P_ACTIONS);
    MtCall c;
    if (!ctl) return 0;
    memset(&c, 0, sizeof c);
    c.x[0] = ctl, c.x[1] = 1;
    return H->call_guest(MAIN + FN_END_ACTION, &c) == MT_OK && action_now(P) != ACT_HUMAN_ZR;
}
/* 1.7.18: a Pokemon with two of the abilities (Lanturn: Generate and Water). The one that acts on a placed object (Burn, Generate) when
   an object stands at the cell in front (at the player's height, one lower or one higher), else the other (Water, Grow). */
static uint64_t object_at(int x, int y, int z);
CAVE3_FN static int ability_pick(int kind, int second, const Target *t) {
    int on_obj = kind == AB_BURN || kind == AB_GENERATE, other_obj = second == AB_BURN || second == AB_GENERATE;
    if (second < 0 || second >= AB_KINDS || on_obj == other_obj) return kind;
    int obj = object_at(t->x, t->y, t->z) || object_at(t->x, t->y - 1, t->z) || object_at(t->x, t->y + 1, t->z);
    return obj == on_obj ? kind : second;
}
static void ability_start(uint64_t P, uint64_t now) {
    int kind = atomic_load(&g_ability), ok, second = -1;
    uint16_t a = action_now(P), form = atomic_load(&g_form);
    Target t;
    if (kind < 0) {   /* Auto: the Pokemon's own ability */
        for (int i = 0; i < ABILITY_COUNT; i++)
            if (ABILITY_OF[i].id == form) kind = ABILITY_OF[i].ability, second = ABILITY_OF[i].second;
        if (kind < 0) {
#ifndef PAP_SWITCH
            char m[120];
            snprintf(m, sizeof m, "%s has no ability this mod can use yet", form_name(form));
            tell(m);
#endif
            return;
        }
    }
    if (in_flight()) {
        tell("Land first to use the ability");
        return;
    }
    if (!action_free(a) && g_ab_action && a == g_ab_action && end_ability_action(P, "used again") > 0) a = action_now(P);
    if (a == ACT_HUMAN_ZR && end_human_zr(P)) a = action_now(P);   /* the game saw ZR first (no pad_block on a Switch) */
    if (!action_free(a)) {
        mt_logf(H, M, MT_LOG_INFO, "ability %s: busy (action %u)", AB_NAMES[kind], a);
        return;
    }
    memset(&t, 0, sizeof t);
    if (!target_front(P, &t)) {
        mt_logf(H, M, MT_LOG_WARN, "ability %s: no position or facing from the game", AB_NAMES[kind]);
        return;
    }
    kind = ability_pick(kind, second, &t);
    static const uint16_t ACT[] = {ACT_GROW, ACT_BURN, ACT_WATER, ACT_GENERATE};
    g_ab_bubble = kind == AB_WATER && sludge_at(t.x, t.y, t.z);   /* sludge not bubbled yet: Bubble it, else the Water Gun */
    ok = request_action(P, g_ab_bubble ? ACT_BUBBLE : ACT[kind]);
    if (ok <= 0 && g_ab_bubble) ok = request_action(P, ACT_WATER);   /* no Bubble animation: the water one */
    a = action_now(P);   /* what the request started (the Bubble may have fallen back to Water's) */
    g_ab_action = ok > 0 && !action_free(a) && a != 0xFFFF ? a : 0, g_ab_started = now;
    mt_logf(H, M, MT_LOG_INFO, "ability %s: animation %s, cell in front (%d, %d, %d), facing %d (player at %.0f %.0f %.0f, yaw %.2f)",
            g_ab_bubble ? "Water (Bubble)" : AB_NAMES[kind], ok > 0 ? "started" : "refused", t.x, t.y, t.z, t.dir, t.px, t.py, t.pz, t.yaw);
    g_ab_kind = kind, g_ab_target = t, g_ab_phase = 1, g_ab_at = now + ABILITY_EFFECT_MS;
}
static void abilities(uint64_t P) {
    uint64_t now = now_ms();
    int press = g_ab_press;
    g_ab_press = PRESS_NONE;
    if (g_ab_phase == 1 && now >= g_ab_at && g_ab_kind == AB_WATER && g_ab_bubble) {   /* Water on sludge: Bubble it */
        const Target *t = &g_ab_target;
        int r = bubble_at(atomic_load(&g_form), t->x, t->y, t->z);
        mt_logf(H, M, MT_LOG_INFO, "ability Water: Bubble around (%d, %d, %d)%s", t->x, t->y, t->z, r < 0 ? ": no town Pokemon to act as" : "");
        tell(r < 0 ? "Bubble needs a Pokemon living in your town" : "Water: Bubble on the sludge (now wash it with Water)");
        g_ab_phase = 0, g_ab_bubble = 0;
        g_ab_ready_at = now + ABILITY_COOLDOWN_MS;
        return;
    }
    if (g_ab_phase) {
        if (now >= g_ab_at) {
            g_ab_phase = 0;
            ability_effect(P, g_ab_kind, &g_ab_target);
            g_ab_ready_at = now + ABILITY_COOLDOWN_MS;
        }
        return;
    }
    if (g_ab_action) {   /* the effect is done: the action finished by itself, something else replaced it, or it is left playing */
        uint16_t a = action_now(P);
        if (a != g_ab_action) g_ab_action = 0;
        else if (now >= g_ab_started + ABILITY_END_MS) end_ability_action(P, "past its animation");
    }
    if (!press || now < g_ab_ready_at) return;
    if (press == PRESS_ZR && atomic_load(&g_fly) && can_fly()) return;   /* a flying Pokemon's ZR flies */
    if (press == PRESS_ZR && (swim_under() || water_deep())) return;   /* under water ZR rises (deep in the water: never the ability) */
    ability_start(P, now);
}

/* The test slot. A script on the PC writes SLOT_MAGIC at SLOT, the arguments, and last a step number at SLOT + 4; the player's next
 * update runs it, writes the result back and clears the step. Layout: +0 u32 magic, +4 u16 step, +6 u16 argument, +8 s16 x, y, z,
 * +0x10 s32 result, +0x14 u32 steps run, +0x18 f32 player x, y, z, yaw, +0x28 s16 the cell in front x, y, z, +0x2E u16 the action
 * playing, +0x30 the cell this mod hands to the game. Steps: 1 Grow at (x, y, z); 2 burn the object at (x, y, z), the argument as
 * w5, as a town Pokemon; 3 request action <argument>; 4 report only (result: the direction faced); 5 the ability, as if its button
 * was pressed; 6 water (x, y, z); 7 turn into form <argument> (0: back); 8 Bubble around (x, y, z). Step 2 with argument 122 powers. */
static void test_slot(uint64_t P) {
    uint32_t magic = 0, done = 0;
    uint16_t step = 0, arg = 0, a;
    int16_t cell[3] = {0, 0, 0}, front[3];
    int32_t result = -1;
    Target t;
    if (!rd(MAIN + SLOT, &magic, 4) || magic != SLOT_MAGIC || !r16(MAIN + SLOT + 4, &step) || !step) return;
    r16(MAIN + SLOT + 6, &arg);
    rd(MAIN + SLOT + 8, cell, sizeof cell);
    memset(&t, 0, sizeof t);
    int have = target_front(P, &t);
    switch (step) {
    case 1: result = grow_at(cell[0], cell[1], cell[2]); break;
    case 2: result = burn_at(burner_id(atomic_load(&g_form)), cell[0], cell[1], cell[2], arg); break;
    case 6: result = water_at(P, cell[0], cell[1], cell[2]); break;
    case 8: result = bubble_at(atomic_load(&g_form), cell[0], cell[1], cell[2]); break;
    case 7:   /* turn into form <argument> (0: back to the player's own character), queued like the menu's choice */
        if (arg) atomic_store(&g_selected, arg);
        want(arg, 0);
        result = 1;
        break;
    case 3: result = request_action(P, arg); break;
    case 9: {   /* end the action playing (a looping emote) */
        uint64_t ctl = r64(P + P_ACTIONS);
        MtCall ec;
        memset(&ec, 0, sizeof ec);
        ec.x[0] = ctl, ec.x[1] = 1;
        result = ctl && H->call_guest(MAIN + FN_END_ACTION, &ec) == MT_OK;
        break;
    }
    case 4: result = have ? t.dir : -1; break;
    case 5:
        result = atomic_load(&g_form) ? 1 : 0;
        if (result) g_ab_press = PRESS_KEY;
        break;
    default: break;
    }
    a = action_now(P);
    front[0] = t.x, front[1] = t.y, front[2] = t.z;
    float pos[4] = {t.px, t.py, t.pz, t.yaw};
    rd(MAIN + SLOT + 0x14, &done, 4);
    done++;
    H->mem_write(MAIN + SLOT + 0x10, &result, 4);
    H->mem_write(MAIN + SLOT + 0x14, &done, 4);
    H->mem_write(MAIN + SLOT + 0x18, pos, sizeof pos);
    H->mem_write(MAIN + SLOT + 0x28, front, sizeof front);
    H->mem_write(MAIN + SLOT + 0x2E, &a, 2);
    mt_logf(H, M, MT_LOG_INFO, "test slot: step %u (argument %u, cell %d %d %d) -> %d; in front (%d, %d, %d), action %u", step, arg,
            cell[0], cell[1], cell[2], result, front[0], front[1], front[2], a);
    step = 0;
    H->mem_write(MAIN + SLOT + 4, &step, 2);
}

/* Diagnostics: while transformed (and 10 s after), each change of the player's form fields goes to pkp.log. The transition
   animation (+0x378A) the game writes is a constant at each place in its code, so it shows where a form change came from. */
static uint64_t g_trace_until;
static void trace(uint64_t P) {
    static uint16_t last[4];
    static uint8_t lastb[3];
    static int have;
    uint16_t v[4] = {0};
    uint8_t b[3] = {0};
    uint64_t now = now_ms();
    if (atomic_load(&g_form)) g_trace_until = now + 10000;
    if (now >= g_trace_until) { have = 0; return; }
    r16(P + P_FORM_NOW, &v[0]), r16(P + P_FORM_WANT, &v[1]), r16(P + P_REQ_STATE, &v[2]), r16(P + P_REQ_ANIM, &v[3]);
    rd(P + P_REQ_GO, b, 3);   /* +0x378C request, +0x378D isDitto, +0x378E transform motion playing */
    int same = have;
    for (int i = 0; i < 4; i++) same &= v[i] == last[i], last[i] = v[i];
    for (int i = 0; i < 3; i++) same &= b[i] == lastb[i], lastb[i] = b[i];
    have = 1;
    if (same) return;
    mt_logf(H, M, MT_LOG_INFO, "trace f%llu: form %u want %u | request %u anim 0x%x go %u ditto %u playing %u | mod form %u",
            (unsigned long long)(H->frame ? H->frame() : 0), v[0], v[1], v[2], v[3], b[0], b[1], b[2], atomic_load(&g_form));
}

/* ---------------------------------------------------------------- Link Play (1.4)
 * The other players' characters are the same kind of character as the player's and run the same update (h_player_tick sees
 * them too). Each game sends its player's wanted form (P_FORM_WANT, through the form_get vfunc, so a transformed player sends
 * the Pokemon) and the others store it with form_set (main+0x271360, the player state receiver). But a game changes another
 * player's form only by playing that form's transformation action (main+0x2F6FCC), and only the game's own six player forms
 * have one. So the Pokemon arrived and was never applied: the others kept seeing the human, and the actions they received,
 * which are played for the wanted form, did not fit the human model, so it stood still in its idle pose.
 * Here each game shows the other players' forms itself, as it does for its own player: it loads the form's animations (holds,
 * 1.6: before asking for the form, so their model is built once, with them), requests the form on their character, and keeps
 * the stand-up stretch off them (probe). Turning back is requested the same way. The game's own forms are left to the game.
 * Up to 1.5 the form was requested first and the model built a second time once the animations had loaded: in between, the
 * model slot was empty and the game crashed when it read it (see "holds"), which three or four players made far more likely. */
#define REMOTE_MAX 4
#define REMOTE_GONE_MS  5000   /* a character not updated for this long has left: its slot is free again */
#define REMOTE_TRIES       5   /* requests for one form that did not take, before waiting for the next form */
#define HB_IDS            12   /* stand-in motions kept per player (standins) */
#define HB_DIAG_MAX       40   /* motion changes of a transformed player near a fruit tree logged by the host, per form */
typedef struct {
    _Atomic uint64_t ch;          /* the other player's character (0 = free slot) */
    _Atomic int shown;            /* in one of this mod's forms (read by h_probe on any thread) */
    _Atomic uint64_t seen;        /* its last update */
    uint16_t id, v[4];            /* its character id; the form fields as last logged */
    uint8_t b[3];
    uint16_t asked;               /* the form last requested for it here */
    uint16_t waiting;             /* the form whose animations it waits for (logged once) */
    int tries;
    uint64_t last_request;
    Holds holds;                  /* as g_holds: its update and model setup only */
    uint64_t hb_at;               /* 1.7.3, the host: when to hit the fruit tree for its headbutt (0: none due) */
    int hb_was;                   /* its last update was in action 917 */
    uint16_t act;                 /* its action as last logged (transformed only) */
    /* 1.7.4: its headbutt as this game sees it (remote_headbutt) */
    uint64_t ent;                 /* its entity (+0x10 = the character), found in [ENTITY_TABLE] */
    uint64_t hb_settle;           /* its form last changed (or was asked for) then: its stand-in now is that change */
    uint32_t mot;                 /* its entity's motion at its last update */
    /* 1.7.5: its stand-in motions, read from its motion set (standins) */
    uint64_t sid_set;             /* the motion set they were read from (0: not read) */
    uint16_t sid[HB_IDS];
    int nsid, hb_in;              /* how many; its motion was a stand-in at its last update */
    int diag;                     /* motion changes logged near a fruit tree (HB_DIAG_MAX) */
} Remote;
static Remote g_remote[REMOTE_MAX];

static int online(void) {
    uint64_t gm = r64(MAIN + GAME_MGR);
    uint8_t f = 0;
    return gm && rd(gm + GM_ONLINE, &f, 1) && (f & 1);   /* GameMgr.online, bit 0 */
}
/* GameMgr+0x90 bit 1: this game hosts the session (main+0xA40BC); bit 2: it joined someone's (main+0x376C4). A guest's game leaves
   world changes to the host: a fruit tree shaken there drops no fruit (main+0x7A82A0 spawns them only when not a guest). */
CAVE2_FN static int session_role(void) {   /* 0 alone, 1 host, 2 guest */
    uint64_t gm = r64(MAIN + GAME_MGR);
    uint8_t f = 0;
    if (!gm || !rd(gm + GM_ONLINE, &f, 1) || !(f & 1)) return 0;
    return f & 4 ? 2 : f & 2 ? 1 : 0;
}
static int remote_slot(uint64_t ch) {
    for (int i = 0; ch && i < REMOTE_MAX; i++)
        if (atomic_load(&g_remote[i].ch) == ch) return i;
    return -1;
}
/* A slot is let go without releasing its holds: the character is gone (or the session over), and releasing a motion set while
   a model might still use it would unbind its animations under it. The packages stay loaded until the world reset, that is all. */
static void remote_free(int i) {
    Remote *R = &g_remote[i];
    atomic_store(&R->shown, 0);
    R->id = 0, R->asked = R->waiting = 0, R->tries = 0, R->last_request = 0;
    R->hb_at = 0, R->hb_was = 0, R->act = 0;
    R->ent = 0, R->hb_settle = 0, R->mot = 0;
    R->sid_set = 0, R->nsid = R->hb_in = 0, R->diag = 0;
    memset(&R->holds, 0, sizeof R->holds);
    atomic_store(&R->ch, 0);
}
static int remote_claim(uint64_t ch, uint16_t id) {
    for (int i = 0; i < REMOTE_MAX; i++) {
        uint64_t none = 0;
        if (!atomic_compare_exchange_strong(&g_remote[i].ch, &none, ch)) continue;
        Remote *R = &g_remote[i];
        R->id = id;
        R->v[0] = 0xFFFF;   /* log the first state */
        atomic_store(&R->seen, now_ms());
        mt_logf(H, M, MT_LOG_INFO, "remote player id 0x%x", id);
        return i;
    }
    return -1;
}
/* From the player's own update: slots of characters that stopped updating (a player left) are freed; all of them once the
   session is over. */
static void remote_sweep(void) {
    int on = online();
    uint64_t now = now_ms();
    for (int i = 0; i < REMOTE_MAX; i++) {
        if (!atomic_load(&g_remote[i].ch)) continue;
        if (on && now - atomic_load(&g_remote[i].seen) < REMOTE_GONE_MS) continue;
        mt_logf(H, M, MT_LOG_INFO, "remote player id 0x%x: gone", g_remote[i].id);
        remote_free(i);
    }
}
static int any_remote_shown(void) {
    for (int i = 0; i < REMOTE_MAX; i++)
        if (atomic_load(&g_remote[i].shown)) return 1;
    return 0;
}
static int remote_shown(uint64_t ch) {
    int i = remote_slot(ch);
    return i >= 0 && atomic_load(&g_remote[i].shown);
}

static void remote_request(Remote *R, uint64_t ch, uint16_t form, uint64_t now) {
    w16(ch + P_REQ_STATE, form);
    w16(ch + P_REQ_ANIM, TRANSFORM_ANIM);
    w8(ch + P_REQ_GO, 1);
    R->last_request = now;
}

/* The model setup of another player's character (h_char_setup): as for the player, a model in one of this mod's forms is built
   only with the form's animations loaded, else as the human until they are (remote_tick then asks for the form again). */
static void remote_model(MtHookCtx *c, uint64_t ch, uint16_t res) {
    int i = remote_slot(ch);
    if (i < 0) return;
    Remote *R = &g_remote[i];
    uint16_t cur = 0;
    r16(ch + P_FORM_NOW, &cur);   /* the model setup builds the current form (vfunc 0x1D0) */
    mt_logf(H, M, MT_LOG_INFO, "remote model id 0x%x: animation resource %u (form %u)", R->id, res, cur);
    w16(H->reg_get(c, 25) + C_MODEL_RES, res);   /* as in h_char_setup: the store this hook point replaces, first */
    if (!mod_form(cur) || !prepare_model(c, &R->holds, ch, cur)) return;
    mt_logf(H, M, MT_LOG_INFO, "remote player id 0x%x: %s (form %u) built before its animations were loaded: as the human until they are",
            R->id, form_name(cur), cur);
    R->last_request = now_ms();
}

/* Another player's update (h_player_tick): show the form that player wants when it is one of this mod's, once its animations are
   loaded, or turn them back from one. One request at a time, REQUEST_GAP_MS apart, as for the player; a form that does not take
   is tried REMOTE_TRIES times. */
CAVE2_FN static void remote_headbutt(uint64_t ch, Remote *R, uint16_t cur);   /* below */
static void remote_tick(uint64_t ch) {
    uint16_t id = 0;
    if (!online() || !r16(ch + P_ID, &id)) return;
    int i = remote_slot(ch);
    if (i >= 0 && g_remote[i].id != id) {   /* the character was freed and made again for another player */
        remote_free(i);
        i = -1;
    }
    if (i < 0) {
        if ((id & 0x800) || (id >> 12) != PLAYER_IDS) return;   /* not a player's id */
        if ((i = remote_claim(ch, id)) < 0) return;
    }
    Remote *R = &g_remote[i];
    uint64_t now = now_ms();
    atomic_store(&R->seen, now);

    uint16_t v[4] = {0};   /* form, want, request, anim */
    uint8_t b[3] = {0};    /* go, isDitto, transform motion playing */
    r16(ch + P_FORM_NOW, &v[0]), r16(ch + P_FORM_WANT, &v[1]), r16(ch + P_REQ_STATE, &v[2]), r16(ch + P_REQ_ANIM, &v[3]);
    rd(ch + P_REQ_GO, b, 3);
    int same = 1;
    for (int k = 0; k < 4; k++) same &= v[k] == R->v[k], R->v[k] = v[k];
    for (int k = 0; k < 3; k++) same &= b[k] == R->b[k], R->b[k] = b[k];
    if (!same)
        mt_logf(H, M, MT_LOG_INFO, "remote trace id 0x%x f%llu: form %u want %u | request %u anim 0x%x go %u ditto %u playing %u", R->id,
                (unsigned long long)(H->frame ? H->frame() : 0), v[0], v[1], v[2], v[3], b[0], b[1], b[2]);

    uint16_t cur = v[0], want = v[1], pending = v[2];
    atomic_store(&R->shown, mod_form(cur) || mod_form(want));
    remote_headbutt(ch, R, cur);   /* its headbutt while transformed, and the host's hit for it */
    holds_tick(&R->holds, cur, want, b[0] ? pending : 0, now);
    if (want != R->asked) R->tries = 0;
    if (want == cur || b[0] || (pending >= 1 && pending <= FORM_MAX)) return;   /* nothing to do, or a change under way */
    if (!mod_form(want) && !mod_form(cur)) return;                              /* the game's own forms: the game does it */
    if (want == 0 || want > FORM_MAX || R->tries >= REMOTE_TRIES) return;
    if (mod_form(want)) {   /* its animations first */
        Hold *h = hold_take(&R->holds, want, 0, now);
        int st = h ? hold_ready(h, now) : LOAD_WAIT;
#ifndef PAP_SWITCH
        if (st == LOAD_NO_ROOM || st == LOAD_STUCK)   /* 1.9.1: room may still come */
            st = (uint32_t)now - h->asked > LOAD_MAX_MS ? LOAD_FAILED : LOAD_WAIT;
#endif
        if (st == LOAD_FAILED) {
            mt_logf(H, M, MT_LOG_WARN, "remote player id 0x%x: %s (form %u) did not load, not shown", R->id, form_name(want), want);
            R->asked = want, R->tries = REMOTE_TRIES;
            return;
        }
        if (st == LOAD_WAIT) {
            if (R->waiting != want)
                mt_logf(H, M, MT_LOG_INFO, "remote player id 0x%x wants %s (form %u): loading it first%s", R->id, form_name(want), want,
                        h ? "" : " (every hold in use)");
            R->waiting = want;
            return;
        }
    }
    R->waiting = 0;
    if (now - R->last_request < REQUEST_GAP_MS) return;
    if (++R->tries == REMOTE_TRIES)
        mt_logf(H, M, MT_LOG_INFO, "remote player id 0x%x: form %u does not take, last try", R->id, want);
    R->asked = want;
    if (mod_form(want))
        mt_logf(H, M, MT_LOG_INFO, "remote player id 0x%x is %s (form %u): shown here", R->id, form_name(want), want);
    else
        mt_logf(H, M, MT_LOG_INFO, "remote player id 0x%x turns from %s into form %u", R->id, form_name(cur), want);
    remote_request(R, ch, want, now);
}

/* main+0x8D12C0 (x0 = the animation package manager), entry: releases every motion set at once, down to no uses, so they lose
   their animations (each set: FN_MSET_REL(resource, 1)); right after it main+0x8CFE40 unloads the animation packages. The game
   calls it only from its world reset (main+0xB6320), which also runs when a Link Play session ends. The holds this mod took (the
   player's form and the other players') are gone with it, so it forgets them, without releasing anything: a release now would
   come out of the next world's own holds. Before 1.5 it did not, and after the session:
   - a Pokemon the player was turned into still counted as loaded, so turning into it again skipped loading its animations
     (the host's broken model until it changed Pokemon), and
   - a hold taken on the human animations while the game had turned the player human (the session's end message) was released
     after the reset from the game's own: the human model broke until a restart (the guest). char_setup no longer takes it.
   1.6: every hold taken before the reset carries the old g_reset_gen and is dropped, unreleased, by its owner's next look. */
static int h_motion_reset(MtHookCtx *c, void *u) {
    (void)c, (void)u;
    int others = 0;
    atomic_fetch_add(&g_reset_gen, 1);
    for (int i = 0; i < REMOTE_MAX; i++)
        if (atomic_load(&g_remote[i].ch)) remote_free(i), others++;
    mt_logf(H, M, MT_LOG_INFO, "the game reset every Pokemon's animations (a new world: the end of a Link Play session, a reload): "
            "forgetting the player's and %d other player(s)'", others);
    return MT_CONTINUE;
}

/* ---------------------------------------------------------------- headbutt (1.7.1)
 * A fruit tree's prompt starts action 917 on the player. The action has no handler: on the human, the Headbutt motion (1340, then
 * 1343) hits the cell in front through the game's hit code (main+0x4296B4 -> FN_HIT_OBJECT, hit type 2), and the tree's vfunc 0x1F8
 * starts its shake; its next update drops the fruit. A Pokemon has no such motion (it plays a stand-in), so nothing hits the tree:
 * the animation played, no fruit fell. So once a transformed player's 917 has played HEADBUTT_HIT_MS (about when the human's motion
 * hits), the mod makes the same hit on the fruit tree nearest the cell in front (within two cells). Found live 2026-11-25:
 * a hardware watchpoint on a tree's shake timer (+0x4C) during the human headbutt. */
#define HEADBUTT_HIT_MS 400
static uint64_t g_hb_at;
static int g_hb_was;
CAVE2_FN static int hit_at(int16_t x, int16_t y, int16_t z, uint32_t type) {   /* the object's answer (1: a tree shakes), -1 failed */
    uint64_t objects = r64(MAIN + OBJECTS);
    MtCall c;
    if (!objects) return -1;
    memset(&c, 0, sizeof c);
    c.x[0] = objects, c.x[1] = 1, c.x[2] = (uint16_t)x, c.x[3] = (uint8_t)y, c.x[4] = (uint16_t)z, c.x[5] = 0, c.x[6] = type;
    if (H->call_guest(MAIN + FN_HIT_OBJECT, &c) != MT_OK) return -1;
    return (int)(c.x[0] & 0xFF);
}
/* The object anchored at the cell (the placed objects' map at objects+0x46D0: node +0 left, +8 right, +0x20 key x | y << 16 |
   z << 32, +0x28 the object), as FN_HIT_OBJECT finds it. 0: none */
CAVE2_FN static uint64_t object_at(int x, int y, int z) {
    uint64_t objects = r64(MAIN + OBJECTS), head = objects + OBJ_MAP, best = head, node = objects ? r64(head) : 0;
    uint64_t key = (uint64_t)(uint16_t)x | (uint64_t)(uint8_t)y << 16 | (uint64_t)(uint16_t)z << 32;
    if (x < 0 || y < 0 || y > 0xFF || z < 0) return 0;
    for (int n = 0; node && n < 64; n++) {
        if (r64(node + 0x20) < key) node = r64(node + 8);
        else best = node, node = r64(node);
    }
    return best != head && r64(best + 0x20) == key ? r64(best + 0x28) : 0;
}
/* The fruit tree a headbutt of this character reaches: the prompt reaches a tree up to two cells away (in game: tree at (964, 33, 920),
   the cell in front (964, 33, 921)), so the mod looks for the fruit tree itself: within two cells of the character, the one nearest
   the cell in front. 1 found (*b = its cell), 0 none, -1 where the character stands and faces could not be read. */
CAVE2_FN static int tree_near(uint64_t ch, Target *t, int *b) {
    static const int8_t DX[4] = {0, 1, 0, -1}, DZ[4] = {1, 0, -1, 0};
    memset(t, 0, sizeof *t);
    if (!target_front(ch, t)) return -1;
    int cx = t->x - DX[t->dir], cz = t->z - DZ[t->dir], best = 1 << 30;
    for (int dx = -2; dx <= 2; dx++)
        for (int dz = -2; dz <= 2; dz++)
            for (int dy = -1; dy <= 1; dy++) {
                int x = cx + dx, y = t->y + dy, z = cz + dz;
                if (r64(object_at(x, y, z)) != MAIN + TREE_VT) continue;
                int d = (x - t->x) * (x - t->x) + (z - t->z) * (z - t->z);
                if (d < best) best = d, b[0] = x, b[1] = y, b[2] = z;
            }
    return best != 1 << 30;
}
/* The hit itself, for the player (who = 0) or, by the host, for another player (who = their character id). */
CAVE2_FN static void headbutt_hit(uint64_t ch, uint16_t who) {
    const char *by_whom = who ? " (another player's)" : "";
    if (who) mt_logf(H, M, MT_LOG_INFO, "headbutt: player id 0x%x, transformed, headbutts: the host hits for it", who);
    Target t;
    int b[3] = {0}, found = tree_near(ch, &t, b), bx = b[0], by = b[1], bz = b[2];
    if (found < 0) {
        mt_logf(H, M, MT_LOG_INFO, "headbutt%s: where the player stands and faces could not be read", by_whom);
        return;
    }
    if (!found) {
        mt_logf(H, M, MT_LOG_INFO, "headbutt%s: no fruit tree near (%d, %d, %d)", by_whom, t.x, t.y, t.z);
        return;
    }
    int r = hit_at((int16_t)bx, (int16_t)by, (int16_t)bz, HIT_HEADBUTT);
    mt_logf(H, M, MT_LOG_INFO, "headbutt%s: the tree at (%d, %d, %d) %s (cell in front (%d, %d, %d))", by_whom, bx, by, bz,
            r > 0 ? "shakes" : r == 0 ? "did not shake (no fruit, or shaken a moment ago)" : "could not be hit", t.x, t.y, t.z);
}
/* 1.7.5: the stand-in, as the game picks it (main+0x6D0858, the motion player under main+0x27B1E0 / 0x7196C0). A motion record's
   info (+8) holds the global motion id it plays (+0x36, as actions ask for them: 1..1999) and the species' own index it plays it
   with (+0x24; +0x3A a variant). A motion the species has not got (a Pokemon asked for the transform's 467 or the headbutt's 796)
   plays the species' record for global 0x2FF instead (0x2FE when the asked motion's flags +0xB bit 5 say so; 0x4A6 / 0x4A7 for a
   player in some state), by its +0x24 index. That index is the record's own id (+0), the id the game sends the other games
   (main+0x26F530, flags bit 6: main+0x71C2F0 = the current record's +0) and plays there (main+0x271360 -> 0x71B590 -> vfunc 0x180).
   Cramorant 242, form 356 188, 214 154, 297 108, 106 156 (recorded). 1.7.4 compared that with the motion id the transform asked
   for (action controller +0x9DA: 467 for every form), so the host never saw a headbutt (Link Play test 2026-11-29). */
static const uint16_t HB_GLOBALS[] = {0x2FF, 0x2FE, 0x4A6, 0x4A7, 796};
/* 1.7.10: a transformed player's headbutt plays emote 32 ("Powerful physical attack", resident action 1016) instead of the
   stand-in, when the form has it (hb_swap). Its motion then is what the other games see, so it counts as a stand-in too. */
#define ACT_HB_ANIM 1016
static uint16_t action_motion(uint16_t a);
static int form_can(uint16_t set, uint16_t act);
static uint16_t player_motion_set(uint64_t P);
static int action_free(uint16_t a);
static int request_action(uint64_t P, uint16_t id);
CAVE2_FN static uint16_t hb_anim_global(void) {
    static uint16_t g;
    if (!g) g = action_motion(ACT_HB_ANIM);
    return g;
}
CAVE2_FN static int hb_global(uint16_t g) {
    for (unsigned k = 0; k < sizeof HB_GLOBALS / sizeof HB_GLOBALS[0]; k++)
        if (g == HB_GLOBALS[k]) return 1;
    return g && g == hb_anim_global();
}
CAVE2_FN static uint16_t motion_global(uint64_t rec) {   /* the global motion id a record plays (0: unknown) */
    uint64_t info = rec ? r64(rec + 8) : 0;
    uint16_t g = 0;
    if (info) r16(info + INFO_GLOBAL, &g);
    return g;
}
CAVE2_FN static int standins(uint64_t E, uint16_t *ids, int max) {   /* the stand-in motion ids of an entity's motion set */
    uint64_t set = E ? r64(E + E_MSET) : 0, recs = set ? r64(set + 0xC8) : 0;
    uint32_t count = 0;
    int n = 0;
    if (!recs || !rd(set + 0xD0, &count, 4)) return 0;
    if (count > 2000) count = 2000;
    for (uint32_t i = 0; i < count && n < max; i++) {
        uint64_t r = r64(recs + 8ull * i), info = r ? r64(r + 8) : 0;
        uint16_t g = 0, v[3] = {0};
        uint32_t own = 0;
        if (!info || !r16(info + INFO_GLOBAL, &g) || !hb_global(g)) continue;
        rd(r, &own, 4), r16(info + INFO_KEY, &v[1]), r16(info + INFO_VARIANT, &v[2]);
        v[0] = (uint16_t)(own < 2000 ? own : 0);
        for (int k = 0; k < 3 && n < max; k++) {
            int dup = v[k] < 1 || v[k] >= 2000;
            for (int j = 0; j < n && !dup; j++) dup = ids[j] == v[k];
            if (!dup) ids[n++] = v[k];
        }
    }
    return n;
}
/* 1.7.6: what the host's copy of a remote plays is not the guest's record. The sender (main+0x26F530) sends the guest's record id
   (main+0x71C2F0: the species' LOCAL index), and the receiver hands it to the entity's play call as a GLOBAL id. Seen in the 1.7.4
   host log (Link Play test 2026-11-29): both times the guest's mod put its Cramorant into the swim idle (local 9: its "flew into the
   water" lines at 113.9 s and 349.2 s), the host's copy showed record 8 (global 9 there; the hover asked for global 8 plays local 7
   too). So the guest's headbutt stand-in, local 242, plays in the host's game as global 242: that record when the set has one (its
   global id is then 242), else the 0x2FF stand-in again (record 242). 1.7.5 matched only the second case.
   1.7.9 (static, 2026-12-01): that reading was wrong. The play call's table (set+0xD4) is keyed by the species' own index: the action
   player main+0x6D0858 turns the global it is asked for into the record's info +0x24 and hands that to FUN_6D6708, which reads the
   same table. So the host plays record 242 itself and the first test is the one that matches; the second is kept (harmless). */
CAVE2_FN static int is_standin(uint32_t mot, uint64_t rec, const uint16_t *ids, int n) {
    uint16_t g = rec ? motion_global(rec) : 0;
    for (int k = 0; k < n; k++)
        if (mot == ids[k] || (g && g == ids[k])) return 1;
    return hb_global(g);
}

/* 1.7.3, Link Play: a guest's game drops no fruit itself (the fruit is the host's to drop, main+0x7A82A0), so a hit made there
   only shook the tree on the guest's screen. The guest's game leaves the hit to the host (remote_headbutt). */
static int g_hb_swap;   /* 1.7.10: this headbutt's 917 was ended for emote 32 */
/* Ends the headbutt's 917 (no motion of its own: the stand-in) and plays emote 32 instead. 1: 917 ended, 0 left as it was. */
CAVE2_FN static int hb_swap(uint64_t P) {
    uint64_t ctl = r64(P + P_ACTIONS);
    MtCall c;
    if (!ctl || !form_can(player_motion_set(P), ACT_HB_ANIM)) return 0;   /* the form has not got it: the stand-in stays */
    memset(&c, 0, sizeof c);
    c.x[0] = ctl, c.x[1] = 1;
    if (H->call_guest(MAIN + FN_END_ACTION, &c) != MT_OK) return 0;
    uint16_t a = action_now(P);
    int ok = action_free(a) ? request_action(P, ACT_HB_ANIM) : 0;
    mt_logf(H, M, MT_LOG_INFO, "headbutt: emote 32 (action %u) instead of the stand-in: %s", ACT_HB_ANIM,
            ok > 0 ? "playing" : a == ACT_HEADBUTT ? "917 did not end" : "refused");
    return a != ACT_HEADBUTT;
}
CAVE2_FN static void headbutt(uint64_t P) {
    uint16_t a = action_now(P), cur = 0, m = 0;
    uint64_t now = now_ms(), ctl;
    int mod = r16(P + P_FORM_NOW, &cur) && mod_form(cur);
    if (mod && a == ACT_HEADBUTT && !g_hb_was) {
        g_hb_at = now + HEADBUTT_HIT_MS;
        g_hb_swap = hb_swap(P);
        a = action_now(P);
    }
    /* swapped: the headbutt lasts while emote 32 plays (or, should it start late, until the hit) */
    int is = mod && (a == ACT_HEADBUTT || (g_hb_swap && (a == ACT_HB_ANIM || (g_hb_at && now < g_hb_at))));
    if (!is) g_hb_swap = 0;
    g_hb_was = is;
    if (!g_hb_at || now < g_hb_at) return;
    g_hb_at = 0;
    if (!is) return;   /* ended early, or the player turned human (the game's own headbutt then) */
    if (session_role() == 2) {
        uint64_t t = r64(MAIN + ENTITY_TABLE), E = t ? r64(t + 0x58) : 0, rec = E ? r64(E + E_MOTION) : 0;
        uint32_t mot = 0;
        uint16_t ids[HB_IDS];
        int n = standins(E, ids, HB_IDS);
        if ((ctl = r64(P + P_ACTIONS)) != 0) r16(ctl + A_MOTION, &m);
        if (rec) rd(rec, &mot, 4);
        uint64_t set = E ? r64(E + E_MSET) : 0, recs = set ? r64(set + 0xC8) : 0;
        uint32_t count = 0, there = 0;   /* the record the host's copy plays: the one whose global id is this record id */
        if (recs && rd(set + 0xD0, &count, 4))
            for (uint32_t i = 0; i < count && i < 2000 && !there; i++) {
                uint64_t r = r64(recs + 8ull * i);
                if (r && motion_global(r) == mot) rd(r, &there, 4);
            }
        mt_logf(H, M, MT_LOG_INFO, "headbutt: in someone else's world the host's game shakes the tree (and drops the fruit) "
                "when it sees this headbutt's motion %u (global %u, asked for %u; %s); the host plays it as global %u: record %u%s", mot,
                motion_global(rec), m, is_standin(mot, rec, ids, n) ? "a stand-in, as the host expects" : "NOT a stand-in: the host will miss it",
                mot, there ? there : mot, there ? "" : " (none: the stand-in again)");
        return;
    }
    headbutt_hit(P, 0);
}

/* 1.7.4: another player's headbutt, as this game sees it. A player's character in someone else's game copies that player's
   MOTIONS, not their actions: the remote state receiver (main+0x271360, flags bit 6) plays the motion id it was sent on the
   character's entity (main+0x71B590: [ENTITY_TABLE] entity, its vfunc 0x20, then vfunc 0x180), while the character's action
   controller only plays what this game itself starts on it. 1.7.3 waited for action 917 there, which never came (Link Play test
   2026-11-28: the guest headbutted twice, no fruit fell). A human's headbutt motion hits the tree in the host's game as well;
   a transformed player's headbutt plays the form's stand-in motion (standins: Cramorant 242), which hits nothing. 1.7.5: each
   game reads a transformed player's stand-ins from that character's motion set, and once the form has been in place HB_SETTLE_MS
   (its transform plays the stand-in too), its motion turning into a stand-in is a headbutt: HEADBUTT_HIT_MS later the host hits
   the fruit tree in front of that player, if there is one. Any other action without a motion of its own looks the same, so it
   can shake a tree only when that player stands facing one. Action 917, should it ever show here, counts too. The host logs
   that player's motion changes near a fruit tree (HB_DIAG_MAX per form), to see what arrives should it still miss. */
#define HB_SETTLE_MS 2500
CAVE2_FN static uint32_t remote_motion(uint64_t ch, Remote *R) {
    uint64_t t = r64(MAIN + ENTITY_TABLE), rec;
    uint32_t id = 0;
    if (!t) return 0;
    if (!R->ent || r64(R->ent + 0x10) != ch) {
        R->ent = 0;
        for (int i = 1; i < (int)ENTITIES && !R->ent; i++) {
            uint64_t e = r64(t + 0x58 + 8ull * i);
            if (e && r64(e + 0x10) == ch) R->ent = e;
        }
    }
    rec = R->ent ? r64(R->ent + E_MOTION) : 0;
    if (rec) rd(rec, &id, 4);   /* the motion record's id */
    return id;
}
CAVE2_FN static void remote_headbutt(uint64_t ch, Remote *R, uint16_t cur) {
    if (!mod_form(cur)) {   /* human (or the game's own forms): the game's own headbutt */
        R->act = 0, R->hb_at = 0, R->hb_was = 0, R->mot = 0, R->sid_set = 0, R->nsid = R->hb_in = 0, R->diag = 0;
        return;
    }
    uint64_t now = now_ms();
    uint16_t a = action_now(ch), was = R->act;
    if (a != was) mt_logf(H, M, MT_LOG_INFO, "remote player id 0x%x (%s) action %u", R->id, form_name(cur), a);
    R->act = a;
    uint32_t mot = remote_motion(ch, R), last = R->mot;
    uint64_t rec = R->ent ? r64(R->ent + E_MOTION) : 0, set = R->ent ? r64(R->ent + E_MSET) : 0;
    R->mot = mot;
    if (set != R->sid_set) {   /* another form (another motion set): its stand-ins, from the set */
        R->sid_set = set, R->hb_settle = now, R->diag = 0;
        R->nsid = standins(R->ent, R->sid, HB_IDS);
        uint16_t *s = R->sid;
        mt_logf(H, M, MT_LOG_INFO, "remote player id 0x%x (%s): %d stand-in motion(s) (what its headbutt plays): %u %u %u %u", R->id,
                form_name(cur), R->nsid, R->nsid > 0 ? s[0] : 0, R->nsid > 1 ? s[1] : 0, R->nsid > 2 ? s[2] : 0, R->nsid > 3 ? s[3] : 0);
    }
    if (R->last_request > R->hb_settle) R->hb_settle = R->last_request;
    if (a == ACT_TRANSFORM && was != ACT_TRANSFORM) R->hb_settle = now;   /* its transform here plays the stand-in too */
    int in = is_standin(mot, rec, R->sid, R->nsid), settled = now - R->hb_settle >= HB_SETTLE_MS, role = session_role();
    int was_in = R->hb_in;
    R->hb_in = in;
    if (role == 1 && settled && mot != last && R->diag < HB_DIAG_MAX) {   /* what arrives near a fruit tree (diagnostics) */
        Target t;
        int b[3];
        if (tree_near(ch, &t, b) > 0) {
            R->diag++;
            mt_logf(H, M, MT_LOG_INFO, "remote player id 0x%x (%s) near the fruit tree at (%d, %d, %d): motion %u (global %u)%s",
                    R->id, form_name(cur), b[0], b[1], b[2], mot, motion_global(rec), in ? ": a stand-in" : "");
        }
    }
    if (in && !was_in && settled) {
        mt_logf(H, M, MT_LOG_INFO, "remote player id 0x%x (%s) plays its stand-in motion %u: a headbutt, or another action with no "
                "motion of its own%s", R->id, form_name(cur), mot, role == 1 ? " (the host hits a fruit tree in front of it, if any)" : "");
        if (!R->hb_at) R->hb_at = now + HEADBUTT_HIT_MS;
    }
    int hb = a == ACT_HEADBUTT;
    if (hb && !R->hb_was && !R->hb_at) R->hb_at = now + HEADBUTT_HIT_MS;
    R->hb_was = hb;
    if (!R->hb_at || now < R->hb_at) return;
    R->hb_at = 0;
    if (role == 1) headbutt_hit(ch, R->id);
}

/* 1.7.2: the transform action left playing. A form change plays action 946 (motion 467) for about 0.2 s. Sometimes it never ends:
   when the player takes off right after transforming, and after a game restart (seen live 2026-11-27, re/live/placerec3_out1.txt:
   946 from the transform until the player landed 12 s later). While it is listed as playing the game refuses every new action,
   so a block taken out of the bag in the air could not be placed (opening the bag on the ground happens to end it). Once the
   mod's form is in place and 946 has played for TRANSFORM_STUCK_MS, it is ended with the game's own cancel. */
#define TRANSFORM_STUCK_MS 1000
static uint64_t g_transform_since;
CAVE2_FN static void transform_tick(uint64_t P) {
    uint16_t form = atomic_load(&g_form), cur = 0;
    uint8_t go = 1;
    uint64_t ctl = r64(P + P_ACTIONS), now = now_ms();
    if (!form || !ctl || action_now(P) != ACT_TRANSFORM || g_load || !r16(P + P_FORM_NOW, &cur) || cur != form
        || !rd(P + P_REQ_GO, &go, 1) || go) {
        g_transform_since = 0;
        return;
    }
    if (!g_transform_since) g_transform_since = now;
    if (now - g_transform_since < TRANSFORM_STUCK_MS) return;
    g_transform_since = 0;
    MtCall c;
    memset(&c, 0, sizeof c);
    c.x[0] = ctl, c.x[1] = 1;
    if (H->call_guest(MAIN + FN_END_ACTION, &c) != MT_OK) {
        mt_logf(H, M, MT_LOG_WARN, "the transform action is still playing: ending it failed");
        return;
    }
    mt_logf(H, M, MT_LOG_INFO, "the transform action was still playing after %d ms: ended%s", TRANSFORM_STUCK_MS,
            action_now(P) == ACT_TRANSFORM ? ", but it still plays" : "");
}

/* 1.7.14: placing and picking up in the air or on the water (tester report 2026-12-03, re/live/pickrec_air.txt).
   - Placing (action 1) pulls the body down whatever motion it plays (the emote menu's action 1015, same motion, does not), so the
     player dropped to the ground, or sank a little on the water. place_motion notes such an action (g_ap_*); while it plays the
     height is held, and once it ends the hover (or swim) motion it started from plays again.
   - Taking off while placing on the ground: the take-off puts the hover motion in place of the action's, so the action never ends
     (listed as playing for 20 s, until the landing) and the game refuses every next action: no placing, no pick-up in flight.
     Placing or picking up still listed while the flying motion plays is ended after AIR_STUCK_MS with the game's own cancel. */
#define AIR_STUCK_MS 300
/* 1.7.14.1: the hold ends as soon as the action's motion is replaced (ZL + ZR dropped the player mid pick-up: the pick-up stayed
   listed, so the height was held for good while the fall played; tester report 2026-12-03), and after AIR_HOLD_MS at most; the
   action, if still listed, is then ended. */
#define AIR_HOLD_MS  450    /* 1.7.15: also how long it plays: the tester wants placing as fast as the human (emote 31 lasts ~2 s) */
static uint64_t g_ap_rec, g_ap_stuck, g_ap_mrec, g_ap_at;
static float g_ap_y;
static uint16_t g_ap_act;
CAVE3_FN static void air_act_tick(uint64_t P) {
    uint64_t t = r64(MAIN + ENTITY_TABLE), E = t ? r64(t + 0x58) : 0, now = now_ms(), ci;
    uint16_t a = action_now(P);
    uint8_t kind = 0;
    if (!E) return;
    if (g_ap_act) {
        uint64_t rec = r64(E + E_MOTION);
        if (a == g_ap_act && !g_ap_mrec && rec != g_ap_rec) g_ap_mrec = rec;   /* the action's own motion, once it plays */
        if (a == g_ap_act && ((g_ap_mrec && rec != g_ap_mrec) || now - g_ap_at > AIR_HOLD_MS)) {   /* replaced, or too long */
            uint64_t set = r64(E + E_MSET), recs = set ? r64(set + 0xC8) : 0;
            MtCall c;
            memset(&c, 0, sizeof c);
            c.x[0] = r64(P + P_ACTIONS), c.x[1] = 1;
            if (c.x[0]) H->call_guest(MAIN + FN_END_ACTION, &c);
            g_ap_act = 0;
            /* the drop (ZL + ZR) puts the idle in place: the player falls. Anything else is the action's own end (the game shows
               the fall a frame before it clears the action; 1.7.15 dropped the player there): back to the hover / swim. */
            if (!recs || rec != r64(recs + 8 * MOTION_IDLE)) w64(E + E_MOTION, g_ap_rec);
            return;
        }
        if (a == g_ap_act) {
            wf(E + E_Y, g_ap_y), wf(E + E_VY, 0.0f);
            return;
        }
        ci = r64(r64(E + E_MOTION) + 8);
        if (atomic_load(&g_form) && (!ci || !rd(ci, &kind, 1) || (kind != INFO_FLYING && kind != INFO_SWIMMING))) w64(E + E_MOTION, g_ap_rec);
        g_ap_act = 0;
        return;
    }
    if (!atomic_load(&g_form) || (a != ACT_PLACE && a != ACT_PICK_UP) || !in_flight()) {
        g_ap_stuck = 0;
        return;
    }
    if (!g_ap_stuck) g_ap_stuck = now;
    if (now - g_ap_stuck < AIR_STUCK_MS) return;
    g_ap_stuck = 0;
    MtCall c;
    memset(&c, 0, sizeof c);
    c.x[0] = r64(P + P_ACTIONS), c.x[1] = 1;
    if (c.x[0]) H->call_guest(MAIN + FN_END_ACTION, &c);
    mt_logf(H, M, MT_LOG_INFO, "action %u was still listed after the take-off: ended (so the next one can start)", a);
}

/* 1.7.2: the phantom gift fruit. Giving a resident food ("look at this") runs the script command FUN_710044C55C: it sets
   P+0x5AF7 = 1 (holding food) and takes the item out. Putting it away is the request byte P+0x5A3D, handled each frame by
   FUN_71002DBFD0; for the human an animation event writes it (FUN_71006FA330, main+0x6FAE90), but a Pokemon's animations have no
   such event, so the fruit stayed in hand, invisible, with "eat / put away" prompts (found live 2026-11-26, re/live/watch_gift*.txt).
   So while transformed: food taken out during a talk (talk controller [main+0x35650F8] + slot P+0x5A39 * 0x2010, state +8, -1 =
   idle) and still held when the talk ends is put away once. Food held before the talk is left alone. A dialogue is a chain of
   talk segments with a frame or two of idle between them (giftrec_out1.txt); putting the food away in such a gap ended the
   dialogue after one line, so the talk must stay idle for GIFT_IDLE_MS first. */
#define TALK_IDLE     0xFFFFFFFFu
#define GIFT_IDLE_MS  500
static uint8_t g_gift_was_food, g_gift_pending;
static uint64_t g_gift_idle_since;
CAVE2_FN static void gift_tick(uint64_t P) {
    uint8_t food = 0, slot = 0;
    uint32_t talk = TALK_IDLE;
    uint64_t t = r64(MAIN + TALK_PTR);
    if (!atomic_load(&g_form) || !rd(P + P_FOOD_HELD, &food, 1)) {
        g_gift_was_food = g_gift_pending = 0, g_gift_idle_since = 0;
        return;
    }
    if (t && rd(P + P_TALK_SLOT, &slot, 1)) rd(t + (uint64_t)slot * TALK_SIZE + 8, &talk, 4);
    if (talk != TALK_IDLE && food && !g_gift_was_food) g_gift_pending = 1;
    if (talk != TALK_IDLE || !food) g_gift_idle_since = 0;
    if (!food) g_gift_pending = 0;
    else if (g_gift_pending && talk == TALK_IDLE) {
        uint64_t now = now_ms();
        if (!g_gift_idle_since) g_gift_idle_since = now;
        if (now - g_gift_idle_since < GIFT_IDLE_MS) {
            g_gift_was_food = food;
            return;
        }
        g_gift_pending = 0, g_gift_idle_since = 0;
        w8(P + P_PUT_AWAY, 1);
        mt_logf(H, M, MT_LOG_INFO, "gift: the food shown in the talk was still in hand: put away");
    }
    g_gift_was_food = food;
}

/* ---------------------------------------------------------------- residents following (1.7.7)
 * As a human, D-pad Up facing a resident plays the beckon motion (global 250) and the resident follows; held, the stop motion (251)
 * sends every follower back. Neither is an action: the motions carry timeline events. Event 46 ('.'): the player's update
 * (main+0x2D9BA0 -> 0x2DA9C0 -> FUN_3FC460) sees motion kind 46 (player vfunc 0x228) on the frame after another kind (vfunc 0x230),
 * picks the nearest resident in a box in front that follows no one, and asks the follow manager [main+0x35659F8] (main+0x404E34 ->
 * 0x657A20 -> add 0x658FC0; the resident's +0x35F0 = leader id, +0x35FC = 1). Event 47 ('/'): player vfunc 0x220 = FUN_2DF220
 * (player, 47) lets every follower in range go (main+0x659588). A Pokemon's motion set has neither motion, so a transformed player's
 * D-pad Up did nothing (found live 2026-11-30: watchpoints on the follower list, guest frame chains).
 * vfunc 0x228 returns the byte P+0x59EC when it is 1..100 (main+0x2DF548), so: a tap of D-pad Up (released before FOLLOW_HOLD_MS)
 * sets it to 46 for FOLLOW_KIND_MS and the game's own code picks and calls the resident (CONFIRMED live 2026-11-30, Azurill);
 * D-pad Up held FOLLOW_HOLD_MS calls FUN_2DF220(player, 47). Not with ZL held (the mod's combos) or an item in hand. Each also
 * starts a resident's emote action on the player when it is free (ACT_FOLLOW_ANIM / ACT_STOP_ANIM), as the human's beckon shows.
 * Link Play (static, 2026-11-30): on a guest, request 0x657A20 and remove 0x659588 send a message (vt main+0x3483140; +0x34 leader,
 * +0x36 follower, +0x38 1 add / 0 remove) that the host's handler main+0x5519BC (only on the host) turns into the same calls; the
 * host's online add 0x6587E0 / remove 0x658560 check the leader is a player (vfuncs 0x1E0, 0x3F0, slot 0x4A8 <= 3), never its
 * form. The mod only stands in for the two motion events, on the local player, so a guest goes through the game's own path. */
#define KIND_FOLLOW      46
#define EVENT_STOP       47
#define ACT_FOLLOW_ANIM  882           /* resident actions, animation only on the player (picked by the user 2026-11-30): */
#define ACT_STOP_ANIM    1022          /* 882 plays global motion 750 (~2 s), 1022 global 803 (~1.7 s); 885 and 888 loop: never use */
#define FOLLOW_HOLD_MS   500
#define FOLLOW_KIND_MS   120
static uint64_t g_fo_down, g_fo_kind_at, g_fo_check_at;
static int g_fo_done, g_fo_followers;
/* How many residents follow someone (-1: unknown). The manager keeps a list {ids, count} at +8 + 0x28 * k: k 0..3 one per player
   slot (Link Play, FUN_2DF220 picks it by the leader's vfunc 0x4A8), k 8 (+0x148) offline. */
static int followers(void) {
    uint64_t mgr = r64(MAIN + FOLLOW_MGR);
    int count = 0, lists = 0;
    if (!mgr) return -1;
    for (int k = 0; k <= 8; k++) {
        if (k > 3 && k < 8) continue;
        uint64_t ids = r64(mgr + 8 + 0x28 * (uint64_t)k), n = r64(mgr + 0x10 + 0x28 * (uint64_t)k);
        if (!ids || n > 64) continue;
        lists++;
        for (uint64_t i = 0; i < n; i++) {
            uint16_t id = 0;
            if (r16(ids + i * 2, &id) && !(id & 0x800) && (unsigned)((id >> 12) - 1) < 4) count++;
        }
    }
    return lists ? count : -1;
}
static void follow_tick(uint64_t P) {
    uint64_t now = now_ms();
    if (g_fo_kind_at && now - g_fo_kind_at >= FOLLOW_KIND_MS) {   /* the follow kind shown long enough: take it back */
        uint8_t k = 0;
        if (rd(P + P_KIND_OVERRIDE, &k, 1) && k == KIND_FOLLOW) w8(P + P_KIND_OVERRIDE, 0);
        g_fo_kind_at = 0, g_fo_check_at = now;
    }
    if (g_fo_check_at && now - g_fo_check_at >= 1500) {   /* a guest's request goes to the host: give it time to answer */
        int n = followers();
        g_fo_check_at = 0;
        if (n > g_fo_followers) mt_logf(H, M, MT_LOG_INFO, "follow: a resident follows (%d following now)", n);
        else mt_logf(H, M, MT_LOG_INFO, "follow: no resident started following (%d following; none in front, or the most already)", n);
    }
    uint32_t b = g_prev_buttons, talk = TALK_IDLE;
    uint8_t slot = 0;
    uint64_t t = r64(MAIN + TALK_PTR);
    if (t && rd(P + P_TALK_SLOT, &slot, 1)) rd(t + (uint64_t)slot * TALK_SIZE + 8, &talk, 4);
    int up = (b & MT_PAD_UP) && !(b & MT_PAD_ZL) && !g_menu && talk == TALK_IDLE && !item_in_hand(P) && in_field(P);
    if (up) {
        if (!g_fo_down) g_fo_down = now, g_fo_done = 0;
        if (!g_fo_done && now - g_fo_down >= FOLLOW_HOLD_MS) {
            int before = followers();
            g_fo_done = 1;
            call(FN_FOLLOW_EVENT, P, EVENT_STOP, 0);
            int anim = action_free(action_now(P)) ? request_action(P, ACT_STOP_ANIM) : 0;
            mt_logf(H, M, MT_LOG_INFO, "follow: D-pad Up held: followers sent back (%d following before, %d now)%s", before, followers(),
                    anim > 0 ? "" : " (no animation: busy)");
        }
        return;
    }
    if (g_fo_down && !g_fo_done && now - g_fo_down < FOLLOW_HOLD_MS && !g_fo_kind_at) {   /* a tap: show the follow kind */
        uint8_t k = 0xFF;
        g_fo_followers = followers();
        if (rd(P + P_KIND_OVERRIDE, &k, 1) && k == 0) {
            w8(P + P_KIND_OVERRIDE, KIND_FOLLOW);
            g_fo_kind_at = now;
            int anim = action_free(action_now(P)) ? request_action(P, ACT_FOLLOW_ANIM) : 0;
            mt_logf(H, M, MT_LOG_INFO, "follow: D-pad Up: calling the resident in front (%d following)%s", g_fo_followers,
                    anim > 0 ? "" : " (no animation: busy)");
        } else mt_logf(H, M, MT_LOG_INFO, "follow: D-pad Up: the motion kind override is in use (%u): not calling", k);
    }
    g_fo_down = 0;
}
/* ---------------------------------------------------------------- emotes while transformed (1.7.7)
 * D-pad Down opens the game's emote wheel; a pick calls FUN_2DEE70(player, emote id, ...) (from the wheel main+0xFB5594), which looks
 * the emote up and starts its action (record +0xC: the human's emotes are actions 500..552, one human motion each, e.g. Celebrate
 * 500 = global 210) through player vfunc 0x338 at main+0x2DF01C. A Pokemon has none of those motions, so the action starter refused
 * and nothing played (found live 2026-11-30: watchpoint on the action controller's +0x984). Hook point main+0x2DF014 `ldr x8, [x19]`
 * (x19 = the character, w1 = the action, w22 = the emote id): for the local transformed player, the human emote action becomes a
 * residents' emote action (animation only) whose first motion the form has: the emote's own one from EMOTES, else the first of
 * EMOTE_FALLBACK the form has. An action's motions: action table [[main+0x35618F0]+0x820]+0x10 -> +0x10 records, record +8 -> entries
 * 0x24 apart, u16 global motion first. */
#define EMOTE_ACT_LO     500
#define EMOTE_ACT_HI     599
typedef struct { uint16_t human, pokemon; } EmoteMap;
static const EmoteMap EMOTES[] = {
    {500, 882},    /* Celebrate */
};
static const uint16_t EMOTE_FALLBACK[] = {882, 1002, 1022, 697};
static uint16_t action_motion(uint16_t a) {   /* the first global motion an action plays (0: none) */
    uint64_t dat = r64(MAIN + DB_GLOBAL), tbl = dat ? r64(r64(dat + 0x10 + 8ull * ACTION_TABLE) + 0x10) : 0, recs = tbl ? r64(tbl + 0x10) : 0;
    uint64_t rec = recs && a && a < 1100 ? r64(recs + 8ull * a) : 0, d = rec ? r64(rec + 8) : 0;
    uint16_t m = 0;
    if (d) r16(d, &m);
    return m < 2000 ? m : 0;
}
/* 1.7.7.1: FUN_71BA40 takes the motion set's number (0..74), not the Pokemon's id: the action starter FUN_27DA60 passes u16
   [character+0x18B0]+0x18 (when [..]+0x22 bit 1 and character+0x245E bit 7 are set). 1.7.7 passed the form id, so every Pokemon
   numbered 75 and up (Cramorant 292) had no emotes and ids under 75 checked some other set. Unknown set: every emote is offered
   and the game decides. */
static uint16_t player_motion_set(uint64_t P) {
    uint64_t s = P ? r64(P + P_MOTION_SET) : 0;
    uint16_t f = 0xFFFF;
    if (s) r16(s + 0x18, &f);
    return f < ENTITIES ? f : 0xFFFF;
}
static int form_can(uint16_t set, uint16_t act) {
    uint16_t m = action_motion(act);
    if (!m) return 0;
    return set == 0xFFFF || (call(FN_HAS_MOTION, set, m, 0) & 1);
}
static int h_emote(MtHookCtx *c, void *u) {
    (void)u;
    uint64_t P = player();
    uint16_t form = atomic_load(&g_form), human = (uint16_t)H->reg_get(c, 1), id = (uint16_t)(H->reg_get(c, 22) & 0xFF), pick = 0;
    if (!P || H->reg_get(c, 19) != P || !form || human < EMOTE_ACT_LO || human > EMOTE_ACT_HI) return MT_CONTINUE;
    uint16_t set = player_motion_set(P);
    for (unsigned k = 0; k < sizeof EMOTES / sizeof EMOTES[0] && !pick; k++)
        if (EMOTES[k].human == human && form_can(set, EMOTES[k].pokemon)) pick = EMOTES[k].pokemon;
    for (unsigned k = 0; k < sizeof EMOTE_FALLBACK / sizeof EMOTE_FALLBACK[0] && !pick; k++)
        if (form_can(set, EMOTE_FALLBACK[k])) pick = EMOTE_FALLBACK[k];
    mt_logf(H, M, MT_LOG_INFO, "emote: wheel emote %u (human action %u) as %s: %s%u", id, human, form_name(form),
            pick ? "Pokemon action " : "none it has, left as ", pick ? pick : human);
    if (pick) H->reg_set(c, 1, pick);
    return MT_CONTINUE;
}

/* ---------------------------------------------------------------- another player's motions (1.7.7)
 * A player's motions reach the other games as the motion RECORD id it plays (sender main+0x26F530: main+0x71C2F0 = the current
 * record's +0, its position in the species' set), and the receiver main+0x271360 hands it to FUN_71B590(s0, u16 *character id,
 * w1 the form that game wants for it, w2 motion, w3, w4) -> entity vfunc 0x180 = main+0x6D6D94, which plays record [set+0xD4 + 2*w2]
 * through vfunc 0x268 (main+0x6E16E0 -> 0x6E2180, the same table). That table is keyed by the species' own index: the action player
 * main+0x6D0858 turns a global into the record's info +0x24 before FUN_6D6708 reads it (the receiver's own checks, main+0x7229E0 /
 * 0x725760 / 0x72AAE0, index the records by w2 as well). Both games load the same set for
 * the same form, so the record id is right as it comes. 1.7.7 turned it into the record's GLOBAL id (info +0x36), read wrongly from
 * that table: the lookup then found no record (form 3: emote 882 = record 89, global 750), so nothing played for the others: no
 * emote, follow call, Water Gun or flying hover (Link Play test 2026-12-01; flying was seen by the others in 1.4.0, before it).
 * 1.7.9: the motion goes through unchanged; the hook stays for the log (a transformed player's motions, once per change). */
static uint16_t record_global(uint64_t E, uint32_t id) {   /* the global motion of the entity's record with this id (0: none) */
    uint64_t set = E ? r64(E + E_MSET) : 0, recs = set ? r64(set + 0xC8) : 0, rec = 0;
    uint32_t count = 0, own = 0;
    uint16_t g = 0;
    if (!recs || !rd(set + 0xD0, &count, 4) || count > 2000) return 0;
    if (id < count && (rec = r64(recs + 8ull * id)) && rd(rec, &own, 4) && own == id) {
    } else {
        rec = 0;
        for (uint32_t i = 0; i < count && !rec; i++) {
            uint64_t r = r64(recs + 8ull * i);
            if (r && rd(r, &own, 4) && own == id) rec = r;
        }
    }
    uint64_t info = rec ? r64(rec + 8) : 0;
    if (info) r16(info + INFO_GLOBAL, &g);
    return g < 2000 ? g : 0;
}
static int h_remote_motion(MtHookCtx *c, void *u) {
    (void)u;
    uint64_t P = player(), ents = r64(MAIN + ENTITY_TABLE), idp = H->reg_get(c, 0);
    uint32_t mot = (uint32_t)H->reg_get(c, 2);
    uint16_t id = 0, oid = 0;
    if (!ents || !idp || !r16(idp, &id) || id >> 12 != 1 || (id & 0x800) || mot - 1 >= 1999) return MT_CONTINUE;
    if (P && r16(P + P_ID, &oid) && oid == id) return MT_CONTINUE;
    for (int i = 0; i < (int)ENTITIES; i++) {
        uint64_t e = r64(ents + 0x58 + 8ull * i), o = e ? r64(e + 0x10) : 0;
        if (!o || o == P || !r16(o + P_ID, &oid) || oid != id) continue;
        static uint16_t last_id[4];
        static uint32_t last_mot[4];
        int k = (id & 0xF) & 3;
        uint16_t want = (uint16_t)H->reg_get(c, 1), have = 0;
        r16(o + P_FORM_NOW, &have);
        if ((mod_form(have) || mod_form(want)) && (last_id[k] != id || last_mot[k] != mot)) {
            last_id[k] = id, last_mot[k] = mot;
            mt_logf(H, M, MT_LOG_INFO, "remote motion: player id %#x (form here %u, sent for %u%s): record %u (global %u)", id, have, want,
                    want == have ? "" : ": not the same, the game drops it", mot, record_global(e, mot));
        }
        return MT_CONTINUE;
    }
    return MT_CONTINUE;
}

/* 1.7.8: an emote plays once. A looping one (sleeping, dancing) ends the first time its motion starts over: the player entity's
   motion record (E+0x228) is the same and its frame time (float E+0x1F0, 0..length) went back. Found live 2026-11-30
   (re/live/animtime.py: action 101 wraps E+0x1F0 95 -> 0 every 1.6 s). EMOTE_LOOP_MS is the backstop. */
#define EMOTE_LOOP_MS 10000
#define E_FRAME       0x1F0
static float g_emo_frame;
static void emote_end(uint64_t P) {
    MtCall c;
    memset(&c, 0, sizeof c);
    c.x[0] = r64(P + P_ACTIONS), c.x[1] = 1;
    H->call_guest(MAIN + FN_END_ACTION, &c);
    g_emo_act = 0, g_emo_rec = 0;
}
static void emote_tick(uint64_t P) {
    uint16_t a = action_now(P);
    if (!g_emo_act) return;
    if (a != g_emo_act) {
        g_emo_act = 0, g_emo_rec = 0;
        return;
    }
    uint64_t t = r64(MAIN + ENTITY_TABLE), E = t ? r64(t + 0x58) : 0, rec = E ? r64(E + E_MOTION) : 0;
    float f = 0.0f;
    if (E) rd(E + E_FRAME, &f, 4);
    int wrapped = rec && rec != g_emo_old && rec == g_emo_rec && f + 0.5f < g_emo_frame;
    g_emo_rec = rec, g_emo_frame = f;
    /* A step of the emote the form has no motion for (record info +0x36, its global id, 0) shows no model: end it there. Seen in
       the sweep of 2026-11-30 for actions 889, 890, 903, 904, 998, 1026, 1032, 1034, 1065, 1093. */
    uint64_t info = rec && rec != g_emo_old ? r64(rec + 8) : 0;
    uint16_t glob = 1;
    if (info) r16(info + INFO_GLOBAL, &glob);
    if (info && !glob) {
        mt_logf(H, M, MT_LOG_INFO, "emote: action %u reached a motion %s lacks: ended", g_emo_act, form_name(atomic_load(&g_form)));
        emote_end(P);
    } else if (wrapped) {
        mt_logf(H, M, MT_LOG_INFO, "emote: action %u started over: ended after one pass", g_emo_act);
        emote_end(P);
    } else if (now_ms() - g_emo_at >= EMOTE_LOOP_MS) emote_end(P);
}

static void follow_forget(uint64_t P) {
    if (g_fo_kind_at && P) {
        uint8_t k = 0;
        if (rd(P + P_KIND_OVERRIDE, &k, 1) && k == KIND_FOLLOW) w8(P + P_KIND_OVERRIDE, 0);
    }
    g_fo_down = g_fo_kind_at = g_fo_check_at = 0;
}

static int h_player_tick(MtHookCtx *c, void *u) {   /* blr x8 near the top of the player's update: x0 = the character */
    (void)u;
    uint64_t P = player(), ch = H->reg_get(c, 0);
    if (P && ch && ch != P) remote_tick(ch);
    if (!P || ch != P) return MT_CONTINUE;
    remote_sweep();
    trace(P);
    buttons(P);
    load_tick(P);
    keep_form(P);
    transform_tick(P);
    air_act_tick(P);
    gift_tick(P);
    interact_tick(P);
    drown_tick(P);
    if (!g_menu && atomic_load(&g_form)) swim_tick(P);
    else if (!atomic_load(&g_form)) swim_forget();
    uint16_t cur = 0;
    r16(P + P_FORM_NOW, &cur);
    holds_tick(&g_holds, cur, atomic_load(&g_form), g_load, now_ms());
#ifndef PAP_SWITCH
    test_slot(P);
    speed_tick(P);
#endif
    if (!g_menu && atomic_load(&g_form) && atomic_load(&g_fly)) fly(P);
    if (!g_menu && atomic_load(&g_form) && atomic_load(&g_abilities)) abilities(P);
    else g_ab_phase = 0, g_ab_action = 0;
    if (atomic_load(&g_form)) headbutt(P);
    else g_hb_at = 0, g_hb_was = 0, g_hb_swap = 0;
    if (atomic_load(&g_form)) follow_tick(P), emote_tick(P);
    else follow_forget(P);
    return MT_CONTINUE;
}

/* ---------------------------------------------------------------- the form patches (v0.3 - v0.5) */
static int h_form_get(MtHookCtx *c, void *u) {   /* entry of the desired-form getter (x0 = character): return the form */
    (void)u;
    uint16_t f = atomic_load(&g_form);
    if (!f || !is_player(H->reg_get(c, 0))) return MT_CONTINUE;
    H->reg_set(c, 0, f);
    return MT_HANDLED;
}
static int h_form_set(MtHookCtx *c, void *u) {   /* entry of the desired-form setter (x0 = character, w1): store the form instead */
    (void)u;
    uint16_t f = atomic_load(&g_form);
    if (f && is_player(H->reg_get(c, 0))) H->reg_set(c, 1, f);
    return MT_CONTINUE;
}
/* RequestState(x0 = character + P_STATE, w1 state): drop "back to human" for the player. While transformed, the game's other
   requests for the player are logged once per state and caller, to find what changes the form (pkp.log). */
static int h_request_state(MtHookCtx *c, void *u) {
    (void)u;
    uint16_t form = atomic_load(&g_form);
    uint64_t P = player();
    if (!form || !P || H->reg_get(c, 0) != P + P_STATE) return MT_CONTINUE;
    uint32_t state = (uint32_t)H->reg_get(c, 1) & 0xFFFF;
    uint64_t from = H->reg_get(c, 30);
    static uint32_t last_state;
    static uint64_t last_from;
    if (state != form && (state != last_state || from != last_from)) {
        last_state = state, last_from = from;
        mt_logf(H, M, MT_LOG_INFO, "the game asked to turn the player into form %u (from main+0x%llx)%s", state,
                (unsigned long long)(from >= MAIN ? from - MAIN : from), state == HUMAN ? ": ignored" : "");
    }
    return state == HUMAN ? MT_HANDLED : MT_CONTINUE;
}
/* main+0x455580 (w0 = local player slot 0 / 1, ...) -> w0 1: turns that player human for an interaction, writing "state 1,
   animation 0x3AF" into its state machine itself (RequestState inlined). Talking to most Pokemon calls it every frame, and the
   conversation waits for the human form (keeping the player transformed here left it stuck). So the game gets its way: this
   only notes the time, and keep_form turns the player back into the Pokemon once the interaction is over. */
static int h_to_human(MtHookCtx *c, void *u) {
    (void)u;
    uint64_t P = player(), g = r64(MAIN + PLAYER_GLOBAL);
    if (!atomic_load(&g_form) || !P || !g || r64(g + G_PLAYER + (((uint32_t)H->reg_get(c, 0) & 0xFF) ? 8 : 0)) != P) return MT_CONTINUE;
    uint64_t now = now_ms(), last = atomic_load(&g_interaction_at), from = H->reg_get(c, 30);
    if (!last || now - last > INTERACTION_QUIET_MS)
        mt_logf(H, M, MT_LOG_INFO, "an interaction turns the player human (from main+0x%llx)", (unsigned long long)(from >= MAIN ? from - MAIN : from));
    atomic_store(&g_interaction_at, now);
    return MT_CONTINUE;
}
/* Animation condition 0x56 = not (wall probe). Function entry: (x0 = &controller, w1 = mode); returns probe ^ (mode == 1).
   For the player while transformed, and for another player shown in one of this mod's forms, the probe counts as true, so the
   idle -> stand-up transition never fires. The probe (main+0x6D5374) finds the character as entity [ENTITY_TABLE] + 0x58 +
   8 * ([[controller] + 8] + 0x1C), whose +0x10 is the character; the player's entity is index 0. */
static int h_probe(MtHookCtx *c, void *u) {
    (void)u;
    int local = atomic_load(&g_form) != 0, remote = any_remote_shown();
    if (!local && !remote) return MT_CONTINUE;
    uint64_t ctl = r64(H->reg_get(c, 0)), owner = ctl ? r64(ctl + 8) : 0;
    uint16_t idx = 0xFFFF;
    if (!owner || !r16(owner + 0x1C, &idx) || idx >= ENTITIES) return MT_CONTINUE;
    if (!(local && idx == 0)) {
        uint64_t t = remote ? r64(MAIN + ENTITY_TABLE) : 0, e = t ? r64(t + 0x58 + 8ull * idx) : 0;
        if (!e || !remote_shown(r64(e + 0x10))) return MT_CONTINUE;
    }
    H->reg_set(c, 0, (uint32_t)H->reg_get(c, 1) == 1 ? 0 : 1);
    return MT_HANDLED;
}

/* 1.7.17: swimming as Totodile (user report 2026-12-04). Animation condition 0xAF (main+0x6F6150; x0 = &controller, w1 = mode)
   is a resident's: it asks the character's vfunc 0x1D8 (a resident, nonzero) and then a byte of the resident's record
   ([vfunc 0x408] + 0x2830 + 0x115), and answers (mode == 1) != that byte. The player's class has 0x1D8 = return 0, so for a player
   it is false whatever the mode. Totodile's motion set puts 0xAF(1) on every way into its swim (idle 1 -> 8, the walks 13-17 ->
   20 / 32 / 38, the fall 42 -> 47) and 0xAF(0) on a second way out of it: as the player the game set the swim state (motion
   controller +0x58 bit 43, which condition 0x12 reads) but the animations never left the ground, and Totodile walked on the lake
   bed (recorded live, re/live/swimflags_toto.txt). Of the 20 motion sets loaded then only Totodile's used 0xAF (re/live/condscan.py).
   For a player in one of this mod's forms (and another player shown in one) it answers as for a resident whose byte is clear, as
   the residents that swim have it: mode 1 true, mode 0 false. Every species that has the condition swims then, not only Totodile. */
CAVE3_FN static int h_swim_cond(MtHookCtx *c, void *u) {
    (void)u;
    int local = atomic_load(&g_form) != 0, remote = any_remote_shown();
    if (!local && !remote) return MT_CONTINUE;
    uint64_t ctl = r64(H->reg_get(c, 0)), owner = ctl ? r64(ctl + 8) : 0;
    uint16_t idx = 0xFFFF;
    if (!owner || !r16(owner + 0x1C, &idx) || idx >= ENTITIES) return MT_CONTINUE;
    if (!(local && idx == 0)) {
        uint64_t t = remote ? r64(MAIN + ENTITY_TABLE) : 0, e = t ? r64(t + 0x58 + 8ull * idx) : 0;
        if (!e || !remote_shown(r64(e + 0x10))) return MT_CONTINUE;
    }
    H->reg_set(c, 0, (uint32_t)H->reg_get(c, 1) == 1 ? 1 : 0);
    return MT_HANDLED;
}

/* The face (1.6.1). Each frame the game picks a player character's face (main+0x266278) and sets it on the model (main+0x71B770:
   the model slot's +0xBE8, 1..30). In water, unless the form is Ditto's Magnet Rise one, it forces face 22, the human's and Surf
   Ditto's underwater face. A Pokemon's model has no such face: the eyes of Froakie, Greninja, Cramorant and others went blank
   while swimming (measured live: +0xBE8 22 swimming, 1 on land, nothing else of the model changed). Hook at main+0x2666C4, just
   before the call: x19 = the character, x20 = its face state (+0x10 = the face chosen before the water override), w22 = the face.
   For a character in one of this mod's forms (the player or another player) face 22 becomes the face it would have had. */
#define FACE_UNDERWATER 22
#define FACE_STATE_BASE 0x10
static int h_face(MtHookCtx *c, void *u) {
    (void)u;
    uint64_t ch = H->reg_get(c, 19), st = H->reg_get(c, 20);
    uint16_t form = 0;
    uint8_t face = 1;
    if (((uint32_t)H->reg_get(c, 22) & 0xFF) != FACE_UNDERWATER || !r16(ch + P_FORM_NOW, &form) || !mod_form(form)) return MT_CONTINUE;
    if (!rd(st + FACE_STATE_BASE, &face, 1) || face < 1 || face > 30 || face == FACE_UNDERWATER) face = 1;
    H->reg_set(c, 22, face);
    return MT_CONTINUE;
}

/* 1.7.1: the bag (and the other buttons) while flying. The player's button handler FUN_710031618c returns early while the body is
   in the air (bit 0 of u16 [P+0x18A8]+0xB8; 0x0002 standing, 0x000F hovering), unless the bag is already open (P+0x53A8 1) or the
   player is the Ditto blob (isDitto 1, which the mod clears for interacting). Found live 2026-11-23: write watchpoint on P+0x53A8
   (the bag) -> FUN_71002F8168 <- 0x318E60 <- 0x31618C. Hook point: main+0x3164A4 `tbz w8, #0, ...` with w8 = those flags and
   x23 = the player: for the local player flying as the mod's Pokemon, the game sees bit 0 clear and handles the buttons as on
   the ground. The flags themselves (physics) are not touched. */
#define BODY_AIR 1u
CAVE2_FN static int h_air_menu(MtHookCtx *c, void *u) {
    (void)u;
    uint64_t P = player();
    if (!P || H->reg_get(c, (int)REG_AIR_PLAYER) != P || !atomic_load(&g_form) || !atomic_load(&g_interact) || !in_flight()) return MT_CONTINUE;
    uint64_t w8 = H->reg_get(c, 8);
    if (w8 & BODY_AIR) H->reg_set(c, 8, w8 & ~(uint64_t)BODY_AIR);
    return MT_CONTINUE;
}

/* 1.9.3, game 3.0.0 only: Remove Accessories while transformed. Beside a Pokemon that wears accessories the game offers, next to Talk,
   to take them off (Y): the target finder main+0x447504 (2.0.1: FUN_71003FFA84), for a Pokemon one can talk to, asks the player's vfunc
   0x100 (main+0x326314: form 2..1000, so transformed) and only for a human asks main+0x2E2CE0 (does it wear any) and sets the button
   handler's flag +0x6C0. That flag shows the prompt and lets Y queue the talk (main+0x348B00, script 0x1575). The rest is a talk like any
   other and needs no motion of the player. Found live 2026-12-13 (write watchpoint on the talk queue). Hook point: main+0x447D40
   `cbz w0, ...` with w0 = that answer, x20 = the player: the local player as the mod's Pokemon counts as human there. */
CAVE2_FN static int h_undress(MtHookCtx *c, void *u) {
    (void)u;
    uint64_t P = player();
    if (P && H->reg_get(c, 20) == P && atomic_load(&g_form) && atomic_load(&g_interact)) H->reg_set(c, 0, 0);
    return MT_CONTINUE;
}

/* 1.7.12: picking things up while flying. The prompt finder (FUN_71003FE150 -> FUN_71003FFA84, case 3 = an item lying in the
   world, which sets bit 3 of P+0x2460 and stores the target) first asks FUN_71003FC81C, which asks the player's vfunc 0x4B0
   (FUN_71002F1740, "can interact now"). That refuses while the body is in the air (bit 0 of u16 [P+0x18A8]+0xB8) unless the form
   is one of Ditto's own air forms (0x99, 0x1F, 0x128) or P+0x5355 is set, so no Pick Up prompt showed in flight and the button
   did nothing. Found live 2026-12-02: memory snapshots with and without the prompt (re/live/promptsnap.py: P+0x2460 9 / 1),
   then a write watchpoint on it. Hook point: main+0x2F1844 `tbz w8, #0, ...` with w8 = those flags and x19 = the player: as
   with air_menu, the game sees bit 0 clear for the local player flying as the mod's Pokemon. */
CAVE2_FN static int h_air_act(MtHookCtx *c, void *u) {
    (void)u;
    uint64_t P = player();
    if (!P || H->reg_get(c, 19) != P || !atomic_load(&g_form) || !atomic_load(&g_interact) || !in_flight()) return MT_CONTINUE;
    uint64_t w8 = H->reg_get(c, 8);
    if (w8 & BODY_AIR) H->reg_set(c, 8, w8 & ~(uint64_t)BODY_AIR);
    return MT_CONTINUE;
}

/* 1 when an entity's motion set has a record for this global motion (what the motion player looks for: info +0x36). FUN_71BA40
   is not that test: the bag asks it before it plays and it said yes (1.7.13 test 2026-12-03: the stand-in still played). */
CAVE3_FN static int set_has_global(uint64_t E, uint32_t g) {   /* E 0 (no entity): 0 */
    uint64_t set = E ? r64(E + E_MSET) : 0, recs = set ? r64(set + 0xC8) : 0;
    uint32_t count = 0;
    if (recs) rd(set + 0xD0, &count, 4);
    for (uint32_t i = 0; i < count && i < 2000; i++)
        if (motion_global(r64(recs + 8ull * i)) == g) return 1;
    return 0;
}
/* 1.7.2: building while flying. The action starter FUN_710027DA60 (player vfunc 0x338, x19 = the action controller, ctrl+0x978 =
   the character) picks a motion for the action from the target, then refuses when a transformed character's form lacks it
   (FUN_710071BA40(form, motion) at main+0x27E570, then FUN_710027B1E0). For placing a block (action 1) beside the body it picks
   motion 740, which Pokemon forms do not have, so A did nothing; the other targets pick 793 / 794, which they do. Found live
   2026-11-27 (re/live/watchw.py with WATCH_CTX=1: the motion is u16 [x29-0x14] when P+0x2464 is written at main+0x27E554).
   Hook point: main+0x27E540 `sub w8, w22, #1`, right after the motion is loaded into w22 (w27 = the form or 0xFFFF, w28 = the
   action): for the local player as the mod's Pokemon placing something, a motion the form lacks becomes one it has. */
#define MOT_PLACE_A      793
#define MOT_PLACE_B      794
#define MOT_PICK_UP      745
/* 1.7.13: placing under water ended in motion 793, which for Cramorant is a long war cry (record 246, ~1.9 s per item; recorded
   2026-12-03, re/live/pickrec_swimplace.txt), while on land the game picks 13 (record 90, a quick peck). Placing as the mod's
   Pokemon now uses 13 whenever the form has it, whatever the game picked; 793 / 794 stay the fallbacks. */
#define MOT_PLACE_QUICK  13
/* 1.7.14: placing in flight or while swimming used 13, a motion on foot, so the player dropped (tester report 2026-12-03). There it
   plays emote 31's motion (action 1015; Cramorant global 814), which the tester saw keep a Pokemon in the air and on the water. */
#define ACT_PLACE_AIR    1015
CAVE3_FN static int h_place_motion(MtHookCtx *c, void *u) {
    (void)u;
    uint64_t P = player(), ctrl = H->reg_get(c, 19);
    uint32_t mot = (uint32_t)H->reg_get(c, 22) & 0xFFFF, form = (uint32_t)H->reg_get(c, 27) & 0xFFFF;
    uint32_t act = (uint32_t)H->reg_get(c, 28) & 0xFFFF;
    if ((act != ACT_PLACE && act != ACT_PICK_UP) || !P || r64(ctrl + 0x978) != P || !atomic_load(&g_form)) return MT_CONTINUE;
    if (form == 0xFFFF || mot - 1 >= 2000) return MT_CONTINUE;
    uint64_t t = r64(MAIN + ENTITY_TABLE), E = t ? r64(t + 0x58) : 0, ci = E ? r64(r64(E + E_MOTION) + 8) : 0;
    uint8_t kind = 0;
    int up = ci && rd(ci, &kind, 1) && (kind == INFO_FLYING || kind == INFO_SWIMMING);
    if (up) g_ap_act = (uint16_t)act, g_ap_rec = r64(E + E_MOTION), g_ap_mrec = 0, g_ap_at = now_ms(), rd(E + E_Y, &g_ap_y, 4);
    uint16_t air = up ? action_motion(ACT_PLACE_AIR) : 0;   /* 1.7.14.1: picking up there too (it used the motion on foot) */
    /* 1.7.15: the emote's own variant for the state: the game plays 820 for emote 31 in flight (Cramorant records 195-197, flying),
       818 on the water (199-200, swimming); 814 is the one on foot. The first motion from 814 on with the current motion's kind. */
    if (air) {
        uint64_t set = r64(E + E_MSET), recs = set ? r64(set + 0xC8) : 0;
        uint32_t count = 0;
        uint16_t pick = 0;
        if (recs) rd(set + 0xD0, &count, 4);
        for (uint32_t i = 0; i < count && i < 2000; i++) {
            uint64_t inf = r64(r64(recs + 8ull * i) + 8);
            uint16_t g = 0;
            uint8_t k = 0;
            if (inf && r16(inf + INFO_GLOBAL, &g) && g >= air && g < air + 12 && rd(inf, &k, 1) && k == kind && (!pick || g < pick)) pick = g;
        }
        if (pick) air = pick;
    }
    if (air && set_has_global(E, air)) {
        if (mot != air) {
            H->reg_set(c, 22, air);
            w16(H->reg_get(c, 29) - 0x14, air);
        }
        return MT_CONTINUE;
    }
    int quick = act == ACT_PLACE && (call(FN_HAS_MOTION, form, MOT_PLACE_QUICK, 0) & 1);
    /* 1.7.13: a pick-up checks the form's own records. Picking up some objects (a utility pole) picks motion 736, which
       FUN_71BA40 says Cramorant has though no record plays it: the stand-in played (land: the happy dance, record 242, also what
       Link Play showed; under water: the war cry, record 246). Recorded 2026-12-03, re/live/pickrec_swimpick.txt. */
    int pick = act == ACT_PICK_UP;
    if (quick ? mot == MOT_PLACE_QUICK : pick ? set_has_global(E, mot) : (call(FN_HAS_MOTION, form, mot, 0) & 1)) return MT_CONTINUE;
    uint32_t sub = quick ? MOT_PLACE_QUICK
                 : (pick && set_has_global(E, MOT_PICK_UP)) ? MOT_PICK_UP
                 : (call(FN_HAS_MOTION, form, MOT_PLACE_A, 0) & 1) ? MOT_PLACE_A
                 : (call(FN_HAS_MOTION, form, MOT_PLACE_B, 0) & 1) ? MOT_PLACE_B : 0;
    if (!sub) return MT_CONTINUE;
    H->reg_set(c, 22, sub);
    w16(H->reg_get(c, 29) - 0x14, (uint16_t)sub);   /* the local the game reads the motion from again */
    return MT_CONTINUE;
}

/* 1.7.13: the bag's motions. Opening the bag (or the main menu: P+0x53A8 = 1, FUN_71002F8168) plays the human's bag motions
   (records 982 / 984, closing 985 / 986: recorded 2026-12-03, re/live/pickrec_furn.txt), which a Pokemon form has not got, so the
   motion player FUN_71006D0858 (x0 = the entity's motion part, entity+0x1B0; w1 = the global motion asked for) played the form's
   stand-in (global 0x2FF: Cramorant 242, a happy dance). The other games copy that record, so in Link Play the player danced each
   time the bag opened (and a host could take it for a headbutt). Hook point: its entry (main+0x6D0858). For the local player as
   the mod's Pokemon, with the bag open or a bag motion asked for, a motion the form lacks becomes its idle: the global its record 1
   plays (Cramorant: global 3; the bag asks for 773, read live 2026-12-03). */
#define MOT_BAG_LO    980
#define MOT_BAG_HI    989
CAVE3_FN static int h_bag_motion(MtHookCtx *c, void *u) {
    (void)u;
    uint64_t P = player(), t, E;
    uint32_t mot = (uint32_t)H->reg_get(c, 1) & 0xFFFF, mode = 0;
    uint16_t cur = 0;
    if (!P || !atomic_load(&g_form) || mot - 1 >= 2000) return MT_CONTINUE;
    if (!(t = r64(MAIN + ENTITY_TABLE)) || !(E = r64(t + 0x58)) || H->reg_get(c, 0) != E + E_MOTION_PART) return MT_CONTINUE;
    rd(P + P_HAND_MODE, &mode, 4);
    if (mode != 1 && (mot < MOT_BAG_LO || mot > MOT_BAG_HI)) return MT_CONTINUE;
    if (!r16(P + P_FORM_NOW, &cur) || !mod_form(cur)) return MT_CONTINUE;
    uint64_t set = r64(E + E_MSET), recs = set ? r64(set + 0xC8) : 0;
    uint32_t count = 0;
    uint16_t idle = recs && rd(set + 0xD0, &count, 4) && count > 1 ? motion_global(r64(recs + 8)) : 0;   /* record 1: the idle */
    if (!idle || idle == mot || set_has_global(E, mot)) return MT_CONTINUE;
#ifndef PAP_SWITCH   /* no log on a Switch (the emulator build's caves are full) */
    static uint64_t logged;   /* the game asks again each frame while the bag is open: one line a second at most */
    uint64_t now = now_ms();
    if (now - logged >= 1000)
        mt_logf(H, M, MT_LOG_INFO, "bag: %s has no motion %u (bag %u): its idle (global %u) instead of the stand-in", form_name(cur), mot,
                mode, idle);
    logged = now;
#endif
    H->reg_set(c, 1, idle);
    return MT_CONTINUE;
}

/* 1.7.19: getting out of an elevator (bug report 2026-12-07: after a ride no resident could be talked to, and an invisible floor rose
   with every jump). The elevator platform (gimmick category 0x24, class vtable main+0x326EB28, state byte +0x64) puts the rider into
   mode 0x13 (P+0x1EC2) for the ride. Getting out (state 6 -> 9) calls FUN_7100725B80 (w0 the rider's entity, x1 the spot in front of
   the doors, w2 the way to face), which starts action 1098, the walk out. Nothing in the elevator takes mode 0x13 off the player again:
   the only thing left that can is an animation's timeline event that sets the mode (main+0x6FD930), as the human's walk out must have.
   A Pokemon has no such animation, so it stayed in the ride's mode for good. Residents get out without an animation: the elevator puts
   them on the same spot and sets mode 2. The same here, for the transformed player, instead of the action (found in the code, not live). */
#define MODE_NORMAL   2
#define MODE_ELEVATOR 0x13
static uint16_t player_motion_set(uint64_t P);
CAVE3_FN static int h_elevator_out(MtHookCtx *c, void *u) {
    (void)u;
    static const float YAW[4] = {0.0f, 1.5707964f, 3.1415927f, -1.5707964f};   /* the game's own, by direction */
    uint64_t P = player();
    uint16_t cur = 0, idx = (uint16_t)H->reg_get(c, 0);
    uint8_t mode = 0;
    uint32_t dir = (uint32_t)H->reg_get(c, 2) & 0xFF;
    MtCall k;
    if (!P || idx == 0xFFFF || idx != player_motion_set(P) || dir > 3 || !r16(P + P_FORM_NOW, &cur) || !mod_form(cur)
        || !rd(P + P_MODE, &mode, 1)) return MT_CONTINUE;
    if (mode != MODE_ELEVATOR) {
        mt_logf(H, M, MT_LOG_INFO, "elevator: getting out in mode %u (not the ride's): left to the game", mode);
        return MT_CONTINUE;
    }
    memset(&k, 0, sizeof k);
    k.x[0] = P, k.x[1] = H->reg_get(c, 1), k.x[2] = k.x[3] = k.x[4] = 1;
    for (int i = 0; i < 4; i++) k.v[0][i] = ((const uint8_t *)&YAW[dir])[i];   /* s0 */
#ifdef PAP_SWITCH   /* (3.0.0's extra argument on the stack: switch_host.c's guest call puts a 0 there) */
    if (H->call_guest(MAIN + FN_PUT_AT, &k) != MT_OK) return MT_CONTINUE;
#else   /* 3.0.0 reads one more argument, always 0, from the stack, where the caller's own data is: put back after the call */
    uint64_t sp = GAME_300 ? H->reg_get(c, MT_REG_SP) : 0, kept = 0;
    if (GAME_300 && !rd(sp, &kept, 8)) return MT_CONTINUE;
    if (GAME_300) w64(sp, 0);
    int put = H->call_guest(MAIN + FN_PUT_AT, &k);
    if (GAME_300) w64(sp, kept);
    if (put != MT_OK) return MT_CONTINUE;
#endif
    memset(&k, 0, sizeof k);
    k.x[0] = P, k.x[1] = MODE_NORMAL, k.x[4] = 1;   /* w4: 3.0.0 only, 1 as the elevator passes it for a resident (2.0.1 ignores it) */
    H->call_guest(MAIN + FN_SET_MODE, &k);
    rd(P + P_MODE, &mode, 1);
    mt_logf(H, M, MT_LOG_INFO, "elevator: %s (form %u) is out%s", form_name(cur), cur, mode == MODE_ELEVATOR ? ", but still in the ride's mode" : "");
    H->reg_set(c, 0, 1);
    return MT_HANDLED;
}

/* ---------------------------------------------------------------- entry */
#ifndef PAP_SWITCH
MT_EXPORT int mod_init(const MtHost *host, MtMod *mod) {
    H = host, M = mod;
    if (!layout_set(H->game_version)) {
        mt_logf(H, M, MT_LOG_ERROR, "made for game 2.0.1 and 3.0.0, not %s", H->game_version ? H->game_version : "?");
        return MT_ERR;
    }
    MAIN = H->module_base("main");
    if (!MAIN) {
        H->log(M, MT_LOG_ERROR, "no main module");
        return MT_ERR;
    }
    static const struct { const char *point; MtHookFn fn; } hooks[] = {
        {"form_get", h_form_get},       {"form_set", h_form_set}, {"request_state", h_request_state},
        {"probe", h_probe},             {"swim_cond", h_swim_cond},
        {"char_setup", h_char_setup},   {"player_tick", h_player_tick}, {"to_human", h_to_human},
        {"motion_reset", h_motion_reset}, {"face", h_face}, {"chair_use", h_chair_use}, {"bed_use", h_bed_use},
        {"attach", h_attach},           {"air_menu", h_air_menu}, {"drown", h_drown},
        {"can_dive", h_can_dive},       {"flag_get", h_flag_get}, {"place_motion", h_place_motion},
        {"emote", h_emote},             {"remote_motion", h_remote_motion}, {"air_act", h_air_act},
        {"bag_motion", h_bag_motion},   {"elevator_out", h_elevator_out},
        {"gfx_arena", h_gfx_arena},     {"gfx_pools", h_gfx_pools}, {"undress", h_undress},
    };
    for (size_t i = 0; i < sizeof hooks / sizeof hooks[0]; i++) {
        if (hooks[i].fn == h_undress && strcmp(H->game_version, "3.0.0")) continue;   /* game 2.0.1 has no accessories */
        int rc = H->hook(M, hooks[i].point, hooks[i].fn, NULL);
        if (rc != MT_OK) {
            mt_logf(H, M, MT_LOG_ERROR, "cannot hook %s (%d)", hooks[i].point, rc);
            return MT_ERR;
        }
    }
    read_settings();
    H->on_config_changed(M, on_config, NULL);
    mt_logf(H, M, MT_LOG_INFO, "ready for game %s: %s turns into %s and back, ZL + D-pad Left / Right picks another, %s or ZL + R3 opens the list; "
            "ZR or ZL + D-pad Down uses the ability (%s%s)", H->game_version, turn_keys(), form_name(atomic_load(&g_selected)), H->config_string(M, "key_menu"),
            atomic_load(&g_ability) < 0 ? "the Pokemon's own" : AB_NAMES[atomic_load(&g_ability)], atomic_load(&g_abilities) ? "" : ", off");
    return MT_OK;
}
#else
/* ---------------------------------------------------------------- Switch entry points
 * build_emulator.py puts a branch to a trampoline at each hook point (the same game instructions as mod.toml's); the trampoline saves
 * every register, calls pap_hook_<point>(registers) and then, for MT_CONTINUE, runs the game's own instruction and goes on, or for
 * MT_HANDLED returns from the game's function. switch_host.c sets everything up at the first stop and calls pap_mod_start. */
int pap_ready(void);
void pap_mod_start(const MtHost *host) {
    H = host, M = 0;
    MAIN = H->module_base("main");
    read_settings();
}
#define PAP_POINT(name, fn)     int pap_hook_##name(MtHookCtx *c) { return pap_ready() && MAIN ? fn(c, NULL) : MT_CONTINUE; }
PAP_POINT(form_get, h_form_get)
PAP_POINT(form_set, h_form_set)
PAP_POINT(request_state, h_request_state)
PAP_POINT(probe, h_probe)
PAP_POINT(swim_cond, h_swim_cond)
PAP_POINT(char_setup, h_char_setup)
PAP_POINT(player_tick, h_player_tick)
PAP_POINT(to_human, h_to_human)
PAP_POINT(motion_reset, h_motion_reset)
PAP_POINT(face, h_face)
PAP_POINT(chair_use, h_chair_use)
PAP_POINT(bed_use, h_bed_use)
PAP_POINT(attach, h_attach)
PAP_POINT(air_menu, h_air_menu)
PAP_POINT(drown, h_drown)
PAP_POINT(can_dive, h_can_dive)
PAP_POINT(flag_get, h_flag_get)
PAP_POINT(place_motion, h_place_motion)
PAP_POINT(emote, h_emote)
PAP_POINT(remote_motion, h_remote_motion)
PAP_POINT(air_act, h_air_act)
PAP_POINT(bag_motion, h_bag_motion)
CAVE3_FN PAP_POINT(elevator_out, h_elevator_out)   /* cave 1 is full */
/* undress (3.0.0) is a few instructions in build_emulator.py (SMALL): no room for the C one */
#endif
