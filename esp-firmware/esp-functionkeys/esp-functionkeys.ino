/*
 * ESP-FUNCTIONKEYS — visual macro-pad GUI, F1-F7 / F13-F19 cheat sheet / touch pad.
 * Base init sequence copied verbatim from Waveshare's official
 * examples/Arduino/examples/10_lvgl_v9_demo (esp-arduino-libs/ESP32_Display_Panel),
 * same as fleet_wall/esp-test.
 *
 * Now sends real USB HID keystrokes on release (2026-09-16) -- requires the
 * board's USB Mode set to USB-OTG/TinyUSB (USBMode=default), not the default
 * Hardware-CDC-and-JTAG mode HID can't run under. CDCOnBoot=cdc kept on too,
 * so Serial console debugging still works over the same port as a composite
 * HID+CDC device. Pattern taken from arduino-esp32's own
 * USB/examples/Keyboard/KeyboardMessage: Keyboard.begin() before USB.begin().
 *
 * Two layouts (medium-hold the top-left cell to switch): layout 0 = F1-F7,
 * layout 1 = F13-F19 (Rectangle Pro window management), drawn as screen
 * icons arranged by window position -- see ICONS[]. The grid notes below
 * (column = F-key, row = modifier) describe layout 0.
 * Grid: 7 columns (F1-F7 or F13-F19) x 4 rows (Ctrl+Shift / Ctrl / Shift / Plain),
 * mirroring the real Hammerspoon posCtrlShift/posCtrl/posShift/posPlain
 * tables -- every modifier variant is its own touch target, column = F-key,
 * so no on-screen modifier toggle is needed at all.
 *
 * Started as a 3-row grid (Ctrl+Shift and Ctrl sharing one cell for F10/
 * F11, the only two keys with all four modifier layers), but that made
 * those two cells ambiguous -- one tap target showing two different
 * keystrokes. Split to 4 rows so every cell is exactly one keystroke,
 * matching the "what you see is the exact key combo" cheat-sheet purpose.
 */

#include <Arduino.h>
#include <esp_display_panel.hpp>
#include <esp_err.h>

#include <lvgl.h>
#include <demos/lv_demos.h>

#include "esp_lv_adapter_arduino.h"

#include <USB.h>
#include <USBHIDKeyboard.h>
#include <Preferences.h>

static USBHIDKeyboard Keyboard;

// Four looks, cycled by holding the cell below for THEME_TOGGLE_MS and
// releasing: THEME_COLOR (default, per-column colors) -> THEME_CLASSIC (the
// original dark-blue/cyan look) -> THEME_AMBER -> THEME_GREEN (1970s/80s
// monochrome CRT looks) -> back to THEME_COLOR. The choice is saved to flash
// (NVS, namespace "fkeys", key "theme") and the board reboots into the next
// one; a normal tap on that cell still sends its keystroke like any other.
// THEME_COLOR keeps the per-column palette (COL_FILL_HEX/COL_DARK_TEXT
// below); the other three are monochrome and use MONO_PALETTES[] instead.
enum Theme { THEME_COLOR = 0, THEME_CLASSIC, THEME_AMBER, THEME_GREEN, THEME_COUNT };
static Theme g_theme = THEME_COLOR;
static uint32_t g_press_ms = 0;

// Three layouts, same 7x4 grid shape. Layout 0 sends F1-F7, layout 1 sends
// F13-F19 (Rectangle Pro does the window moves), layout 2 combines them
// (see COMBO_LAYOUT). Hold the top-left cell (THEME_TOGGLE_ROW/COL):
//   < LAYOUT_TOGGLE_MS             -> sends its keystroke (in layout 2:
//                                     short or long, split at LONG_PRESS_MS)
//   LAYOUT_TOGGLE_MS..THEME_TOGGLE_MS -> next layout, sends NOTHING
//   >= THEME_TOGGLE_MS             -> next theme + reboot, sends NOTHING
// The border turns white at the long-press tier (layout 2), yellow at the
// layout tier and red at the theme tier while the finger is still down.
#define LAYOUT_COUNT 3
#define KEY_SETS     2 // key/color tables: 0 = F1-F7, 1 = F13-F19 + F9-F11
// Layout 2 (combined): layout 1's icons + layout 0's labels. Short press sends
// layout 0's keystroke for that position, long press sends layout 1's.
#define COMBO_LAYOUT 2
#define LONG_PRESS_MS    500
#define LAYOUT_TOGGLE_MS 1500 // must stay > LONG_PRESS_MS
static int g_layout = COMBO_LAYOUT; // boot default
static int g_hold_tier = 0; // 0 none, 1 long press, 2 layout, 3 theme (feedback state)
#define THEME_TOGGLE_ROW 0
#define THEME_TOGGLE_COL 0
#define THEME_TOGGLE_MS  3000 // must stay > LAYOUT_TOGGLE_MS

using namespace esp_panel::drivers;
using namespace esp_panel::board;

#define COL_BG lv_color_hex(0x050d14) // page background, shows as the thin gap between cells

// One palette per monochrome theme (indexed by Theme, THEME_COLOR's slot
// unused). CRT amber/green pick a near-black cell fill and a bright, fully
// saturated border/text in that single hue -- no gradient, like a real
// phosphor display. Classic keeps its original dark-blue/cyan values.
struct MonoPalette {
    uint32_t cell, border, text, text_dim, fkey, pressed_bg, pressed_text, pressed_brd;
};
static const MonoPalette MONO_PALETTES[THEME_COUNT] = {
    /* THEME_COLOR   */ {0, 0, 0, 0, 0, 0, 0, 0}, // unused
    /* THEME_CLASSIC */ {0x0a1c2e, 0x22d3ee, 0x5fd6ee, 0x6b93a8, 0x4f7488, 0x14495c, 0xffffff, 0x8febff},
    /* THEME_AMBER   */ {0x120a00, 0xffb000, 0xffb000, 0xa5730a, 0x8a5f08, 0x2e1c00, 0xffe9b3, 0xffcf66},
    /* THEME_GREEN   */ {0x001200, 0x33ff33, 0x33ff33, 0x1f9e1f, 0x1a7f1a, 0x002e00, 0xccffcc, 0x8cff8c},
};

#define N_COLS 7
#define N_ROWS 4
// Size of the per-layout key tables: the 7 column keys, plus 3 extra keys
// that only layout 1 icons use (F9-F11 = left half / maximize / right half).
#define N_KEYS 10
#define K_F9   7
#define K_F10  8
#define K_F11  9

// Up to 2 lines of primary content per cell (blank cell = zero lines), plus
// an optional smaller "(cyc)" tag below it. LV_SYMBOL_UP (not a raw "↑")
// because LVGL's default font subset doesn't include arbitrary Unicode
// arrows -- same class of bug fixed for FLEET_WALL's UTF-8 middle-dot.
struct CellSpec {
    const char *lines[2];
    int line_count;
    const char *tag; // sub-tag text under the label, e.g. "(cyc)"; "" = none
};

// [layout][key]. Layout 0 = F1-F7, layout 1 = F13-F19 + F9-F11 (K_F9..K_F11).
static const char *FKEYS[KEY_SETS][N_KEYS] = {
    {"F1", "F2", "F3", "F4", "F5", "F6", "F7"},
    {"F13", "F14", "F15", "F16", "F17", "F18", "F19", "F9", "F10", "F11"},
};
static const uint8_t FKEY_CODES[KEY_SETS][N_KEYS] = {
    {KEY_F1, KEY_F2, KEY_F3, KEY_F4, KEY_F5, KEY_F6, KEY_F7},
    {KEY_F13, KEY_F14, KEY_F15, KEY_F16, KEY_F17, KEY_F18, KEY_F19,
     KEY_F9, KEY_F10, KEY_F11},
};

// Which modifiers each row's keystroke holds down. Row order matches MOD_TAG
// below: 0=Ctrl+Shift, 1=Ctrl, 2=Shift, 3=Plain (no modifier).
static const bool ROW_CTRL[N_ROWS]  = {true,  true,  false, false};
static const bool ROW_SHIFT[N_ROWS] = {true,  false, true,  false};

// One modifier tag per row, shown small next to the F-key reference in each
// cell's corner (e.g. "^Sh F10") instead of prefixed onto the big action
// word. Plain row has no tag -- bare F-key only. Text, not icons: an
// LV_SYMBOL_UP icon and a literal "^" looked near-identical at 14px, so
// Shift is spelled out ("Sh") rather than risking another symbol collision.
static const char *MOD_TAG[N_ROWS] = {"^Sh", "^", "Sh", ""};

// [row][col] -- row 0 = Ctrl+Shift, row 1 = Ctrl, row 2 = Shift, row 3 = Plain.
// Pad = F1-F7 (F8-F12 laptop keys and F13-F19 extended keys are not on the pad).
// Blank cells (line_count 0) are unlabeled (same color, not dimmed) but STILL send
// their keystroke, so a Hammerspoon binding can be added without touching
// this file.
// No modifier symbols in the action text itself anymore -- see MOD_TAG above.
// Each cell's last field is a free-text sub-tag shown under the label
// (small font, same row/col as the old "(cyc)" tag) -- "" for none, or any
// string you want, e.g. "(cyc)", "(hold)", "(2x)".
//
// ====================================================================
// AFTER EDITING A GRID, YOU MUST REFLASH THE BOARD, OR NOTHING CHANGES:
//   cable in UART1 connector (port /dev/cu.usbmodem5B5E0664711), then:
//     ./flash.esp.keypad          (from the scripts repo root)
//   or ./flash-fkeys.sh           (from this esp-functionkeys/ directory)
//   Then move the cable to the USB connector to use it as a keyboard again.
//   SAVE THE FILE FIRST -- an unsaved edit compiles the old content and
//   the flasher reports "no changed sectors," silently flashing nothing new.
// ====================================================================
// Layout 0 (F1-F7) text labels. Position = keystroke: the row's modifiers +
// the column's F-key.
static const CellSpec GRID[N_ROWS][N_COLS] = {
    { // row -- Ctrl+Shift
        {{"", ""}, 0, ""},
        {{"", ""}, 0, ""},
        {{"", ""}, 0, ""},
        {{"", ""}, 0, ""},
        {{"", ""}, 0, ""},
        {{"", ""}, 0, ""},
        {{"Jump", ""}, 1, "(list)"},
    },
    { // row -- Ctrl
        {{"", ""}, 0, ""},
        {{"", ""}, 0, ""},
        {{"", ""}, 0, ""},
        {{"", ""}, 0, ""},
        {{"open", "iTerm"}, 2, ""},
        {{"Restore", ""}, 1, "(min)"},
        {{"Jump", ""}, 1, ""},
    },
    { // row -- Shift
        {{"Delay", ""}, 1, ""},
        {{"Scroll", ""}, 1, ""},
        {{"new", ""}, 1, ""},
        {{"new", ""}, 1, ""},
        {{"new", ""}, 1, ""},
        {{"Min", ""}, 1, ""},
        {{"Tear", ""}, 1, ""},
    },
    { // row -- Plain
        {{"Area", ""}, 1, ""},
        {{"Full", ""}, 1, ""},
        {{"Term", ""}, 1, "(cyc)"},
        {{"iTerm", ""}, 1, "(cyc)"},
        {{"Finder", ""}, 1, "(cyc)"},
        {{"Max", ""}, 1, ""},
        {{"Move", ""}, 1, ""},
    },
};

// Layout 1 (F13-F19) is drawn as icons instead of words, and its cells are
// arranged by where the window lands on screen, NOT by F-key order. So each
// cell names its own keystroke: key_row (a ROW_CTRL/ROW_SHIFT row: 0 =
// Ctrl+Shift, 1 = Ctrl, 2 = Shift, 3 = Plain) and key_col (0 = F13 .. 6 = F19,
// or K_F9..K_F11). The actions live in Rectangle Pro (plain F9-F11 and F13-F19
// are forwarded by Hammerspoon to ctrl+opt+Left/Return/Right, D/F/G, U/I/J/K).
//   TILE(key_row, key_col, cols, rows, c, r): screen split cols x rows with
//        tile (c, r) filled -- thirds, quarters, sixths, eighths.
//   SNAP(key_row, key_col, h, v): empty screen with a solid block against an
//        edge or corner; h/v: 0 = left/top, 1 = middle, 2 = right/bottom.
#define ICON_LAYOUT 1
struct IconSpec {
    uint8_t key_row, key_col;
    bool snap;
    uint8_t cols, rows; // TILE only
    uint8_t c, r;       // TILE: filled tile. SNAP: block anchor h, v
};
#define TILE(kr, kc, cols, rows, c, r) {kr, kc, false, cols, rows, c, r}
#define SNAP(kr, kc, h, v)             {kr, kc, true, 0, 0, h, v}
static const IconSpec ICONS[N_ROWS][N_COLS] = {
    { // snap TL, 1/4 TL, left half, maximize, right half, 1/4 TR, snap TR
        SNAP(0, 3, 0, 0), TILE(3, 3, 2, 2, 0, 0),
        TILE(3, K_F9, 2, 1, 0, 0), TILE(3, K_F10, 1, 1, 0, 0), TILE(3, K_F11, 2, 1, 1, 0),
        TILE(3, 4, 2, 2, 1, 0), SNAP(0, 4, 2, 0),
    },
    { // top: eighths and sixths, interleaved left to right
        TILE(1, 3, 4, 2, 0, 0), TILE(1, 0, 3, 2, 0, 0),
        TILE(1, 4, 4, 2, 1, 0), TILE(1, 1, 3, 2, 1, 0),
        TILE(1, 5, 4, 2, 2, 0), TILE(1, 2, 3, 2, 2, 0),
        TILE(1, 6, 4, 2, 3, 0),
    },
    { // bottom: eighths and sixths
        TILE(2, 3, 4, 2, 0, 1), TILE(2, 0, 3, 2, 0, 1),
        TILE(2, 4, 4, 2, 1, 1), TILE(2, 1, 3, 2, 1, 1),
        TILE(2, 5, 4, 2, 2, 1), TILE(2, 2, 3, 2, 2, 1),
        TILE(2, 6, 4, 2, 3, 1),
    },
    { // snap BL, 1/4 BL, thirds 1-3, 1/4 BR, snap BR
        SNAP(0, 5, 0, 2), TILE(3, 5, 2, 2, 0, 1),
        TILE(3, 0, 3, 1, 0, 0), TILE(3, 1, 3, 1, 1, 0), TILE(3, 2, 3, 1, 2, 0),
        TILE(3, 6, 2, 2, 1, 1), SNAP(0, 6, 2, 2),
    },
};

// Per-column colors, per layout. Layout 0: teal x2 (capture), blue x3
// (apps), teal x2 (window) -- same blue/teal family as layout 1. Layout 1: blue (F13-F15: thirds/sixths/snap
// halves/maximize on F9-F11), teal (F16-F19: quarters/eighths/snap corners).
static const uint32_t COL_FILL_HEX[KEY_SETS][N_KEYS] = {
    {0x0D9488, 0x0D9488, 0x2563EB, 0x2563EB, 0x2563EB, 0x0D9488, 0x0D9488},
    {0x2563EB, 0x2563EB, 0x2563EB, 0x0D9488, 0x0D9488, 0x0D9488, 0x0D9488,
     0x2563EB, 0x2563EB, 0x2563EB},
};
static const bool COL_DARK_TEXT[KEY_SETS][N_KEYS] = {
    {false, false, false, false, false, false, false},
    {false, false, false, false, false, false, false, false, false, false},
};

// Per-cell context handed to the event callback so it knows which
// keystroke to send and which colors to restore after a press.
struct CellCtx {
    lv_obj_t *content; // nullptr for blank cells
    int row, col;           // screen position
    int key_set, key_row, key_col; // short press: key table, modifier row, F-key column
    bool has_long;                 // combined layout only
    int long_row, long_col;        // long press, always from key table 1
    lv_color_t fill;   // resting fill
    lv_color_t border; // resting border
};
static CellCtx CELL_CTX[N_ROWS][N_COLS];

// Sends the real USB HID keystroke for one grid cell -- the modifier(s) for
// key_row (see ROW_CTRL/ROW_SHIFT) plus the F-key for key_col. Held for
// a few ms rather than an instant press+release, matching how a real
// physical chord is timed (both keys down together, briefly, then up).
// Sends one chord: optional Ctrl/Shift/Option plus a key.
static void send_chord(bool ctrl, bool shift, bool alt, uint8_t key) {
    if (ctrl)  Keyboard.press(KEY_LEFT_CTRL);
    if (shift) Keyboard.press(KEY_LEFT_SHIFT);
    if (alt)   Keyboard.press(KEY_LEFT_ALT);
    Keyboard.press(key);
    delay(15);
    Keyboard.releaseAll();
}

static void send_keystroke(int key_set, int key_row, int key_col) {
    // Left half / maximize / right half go straight to Rectangle Pro as
    // Ctrl+Option+Left/Return/Right: F9-F11 themselves are the ninths now.
    if (key_set == 1 && key_col >= K_F9) {
        static const uint8_t HALF_KEYS[3] = {KEY_LEFT_ARROW, KEY_RETURN, KEY_RIGHT_ARROW};
        send_chord(true, false, true, HALF_KEYS[key_col - K_F9]);
        return;
    }
    // Blank cells send too -- no line_count guard on purpose.
    if (ROW_CTRL[key_row])  Keyboard.press(KEY_LEFT_CTRL);
    if (ROW_SHIFT[key_row]) Keyboard.press(KEY_LEFT_SHIFT);
    Keyboard.press(FKEY_CODES[key_set][key_col]);
    delay(15);
    Keyboard.releaseAll();
}

static void advance_theme_and_restart(void) {
    Theme next = (Theme)((g_theme + 1) % THEME_COUNT);
    Preferences prefs;
    prefs.begin("fkeys", false);
    prefs.putUChar("theme", (uint8_t)next);
    // Carry the current layout across THIS reboot only; setup() reads and
    // erases it, so a power cycle (e.g. moving the cable) boots to the default layout.
    prefs.putUChar("layout", (uint8_t)g_layout);
    prefs.end();
    Serial.printf("Theme -> %d, restarting\n", (int)next);
    delay(50);
    ESP.restart();
}

static void build_ui(void);

// Rebuild the whole screen for the new g_layout. Run via lv_async_call, NOT
// directly from the touch callback: that callback belongs to a cell that
// lv_obj_clean() is about to delete.
static void rebuild_ui_async(void *) {
    build_ui();
}

static void switch_layout(void) {
    g_layout = (g_layout + 1) % LAYOUT_COUNT;
    Serial.printf("Layout -> %d\n", g_layout);
    lv_async_call(rebuild_ui_async, nullptr);
}

static bool is_toggle_cell(const CellCtx *ctx) {
    return ctx->row == THEME_TOGGLE_ROW && ctx->col == THEME_TOGGLE_COL;
}

// Visual cue while holding: white border = release now for the long-press
// keystroke (combined layout), yellow = switch layout, red = change theme
// (the last two on the toggle cell only).
static void hold_feedback(lv_obj_t *cell, int tier) {
    if (tier == g_hold_tier) return;
    g_hold_tier = tier;
    lv_color_t c = (tier == 3) ? lv_color_hex(0xFF3B30)
                 : (tier == 2) ? lv_color_hex(0xFFD400) : lv_color_white();
    lv_obj_set_style_border_color(cell, c, 0);
    lv_obj_set_style_border_width(cell, 6, 0);
    lv_obj_set_style_shadow_color(cell, c, 0);
}

static void show_ninths_async(void *);

// The combined layout's top-row middle cell opens the ninths pop-up.
static bool is_ninths_cell(const CellCtx *ctx) {
    return g_layout == COMBO_LAYOUT && ctx->row == 0 && ctx->col == 3;
}

static void cell_event_cb(lv_event_t *e) {
    lv_obj_t *cell = (lv_obj_t *)lv_event_get_target(e);
    lv_event_code_t code = lv_event_get_code(e);
    CellCtx *ctx = (CellCtx *)lv_event_get_user_data(e);
    lv_obj_t *content = ctx->content;

    if (code == LV_EVENT_PRESSING) {
        uint32_t held = millis() - g_press_ms;
        if (is_toggle_cell(ctx) && held >= THEME_TOGGLE_MS)        hold_feedback(cell, 3);
        else if (is_toggle_cell(ctx) && held >= LAYOUT_TOGGLE_MS)  hold_feedback(cell, 2);
        else if (ctx->has_long && held >= LONG_PRESS_MS)           hold_feedback(cell, 1);
    } else if (code == LV_EVENT_PRESSED) {
        g_press_ms = millis();
        g_hold_tier = 0;
        if (g_theme != THEME_COLOR) {
            const MonoPalette &pal = MONO_PALETTES[g_theme];
            lv_obj_set_style_bg_color(cell, lv_color_hex(pal.pressed_bg), 0);
            lv_obj_set_style_border_color(cell, lv_color_hex(pal.pressed_brd), 0);
            lv_obj_set_style_shadow_color(cell, lv_color_hex(pal.border), 0);
            if (content) lv_obj_set_style_text_color(content, lv_color_hex(pal.pressed_text), 0);
        } else {
            // Saturated fills can't "glow" by brightening like the old dark
            // cells did -- lighten the fill and flash a white border instead.
            lv_obj_set_style_bg_color(cell, lv_color_mix(lv_color_white(), ctx->fill, 90), 0);
            lv_obj_set_style_border_color(cell, lv_color_white(), 0);
            lv_obj_set_style_shadow_color(cell, lv_color_white(), 0);
        }
        lv_obj_set_style_shadow_width(cell, 22, 0);
        lv_obj_set_style_shadow_spread(cell, 2, 0);
        lv_obj_set_style_shadow_opa(cell, LV_OPA_70, 0);
    } else if (code == LV_EVENT_RELEASED || code == LV_EVENT_PRESS_LOST) {
        lv_obj_set_style_bg_color(cell, ctx->fill, 0);
        lv_obj_set_style_border_color(cell, ctx->border, 0);
        lv_obj_set_style_border_width(cell, 2, 0);
        g_hold_tier = 0;
        lv_obj_set_style_shadow_width(cell, 0, 0);
        lv_obj_set_style_shadow_opa(cell, LV_OPA_TRANSP, 0);
        if (g_theme != THEME_COLOR && content) {
            lv_obj_set_style_text_color(content, lv_color_hex(MONO_PALETTES[g_theme].text), 0);
        }
        // Fire on an actual release (finger lifted while still on the cell),
        // not on PRESS_LOST (finger dragged off) -- matches a real button's
        // behavior, where dragging off before releasing cancels the press.
        if (code == LV_EVENT_RELEASED) {
            // Holds on the toggle cell act INSTEAD of sending a keystroke:
            // long = next theme (reboot), medium = switch layout.
            uint32_t held = millis() - g_press_ms;
            if (is_toggle_cell(ctx)) {
                if (held >= THEME_TOGGLE_MS) {
                    advance_theme_and_restart();
                    return;
                }
                if (held >= LAYOUT_TOGGLE_MS) {
                    switch_layout();
                    return;
                }
            }
            if (is_ninths_cell(ctx)) {
                if (held >= LONG_PRESS_MS)
                    send_chord(true, true, false, FKEY_CODES[1][K_F10]); // Ctrl+Shift+F10
                else
                    lv_async_call(show_ninths_async, nullptr);
            } else if (g_layout == COMBO_LAYOUT && ctx->row == 0 && (ctx->col == 2 || ctx->col == 4)) {
                send_keystroke(1, ctx->long_row, ctx->long_col); // left / right half, any press
            } else if (ctx->has_long && held >= LONG_PRESS_MS) {
                send_keystroke(1, ctx->long_row, ctx->long_col);
            } else {
                send_keystroke(ctx->key_set, ctx->key_row, ctx->key_col);
            }
        }
    }
}

// Icon size in px. (ICON_W - ICON_LINE) divides evenly by 2, 3 and 4.
#define ICON_W    86
#define ICON_H    58
#define ICON_LINE 2
#define SNAP_W    34
#define SNAP_H    24
#define NO_TILE   255 // TILE(.., NO_TILE, ..): grid lines only

static void icon_rect(lv_layer_t *layer, lv_draw_rect_dsc_t *dsc, int x, int y, int w, int h) {
    lv_area_t a;
    a.x1 = x;
    a.y1 = y;
    a.x2 = x + w - 1;
    a.y2 = y + h - 1;
    lv_draw_rect(layer, dsc, &a);
}

// Draws one layout 1 icon as plain rectangles (one LVGL object per cell, no
// images or fonts). The color comes from the object's text color, so the
// pressed-state recoloring in cell_event_cb() works for icons and labels alike.
static void icon_draw_cb(lv_event_t *e) {
    lv_obj_t *obj = (lv_obj_t *)lv_event_get_target(e);
    const IconSpec *ic = (const IconSpec *)lv_event_get_user_data(e);
    lv_layer_t *layer = lv_event_get_layer(e);
    lv_area_t box;
    lv_obj_get_coords(obj, &box);
    const int x0 = box.x1, y0 = box.y1;
    const int w = lv_area_get_width(&box), h = lv_area_get_height(&box);
    const int span_w = w - ICON_LINE, span_h = h - ICON_LINE;

    lv_draw_rect_dsc_t dsc;
    lv_draw_rect_dsc_init(&dsc);
    dsc.bg_color = lv_obj_get_style_text_color(obj, LV_PART_MAIN);

    // inner grid lines, slightly faded so the filled tile stands out
    if (!ic->snap) {
        dsc.bg_opa = LV_OPA_60;
        for (int i = 1; i < ic->cols; i++)
            icon_rect(layer, &dsc, x0 + i * span_w / ic->cols, y0, ICON_LINE, h);
        for (int i = 1; i < ic->rows; i++)
            icon_rect(layer, &dsc, x0, y0 + i * span_h / ic->rows, w, ICON_LINE);
    }

    // screen outline
    dsc.bg_opa = LV_OPA_COVER;
    icon_rect(layer, &dsc, x0, y0, w, ICON_LINE);
    icon_rect(layer, &dsc, x0, y0 + span_h, w, ICON_LINE);
    icon_rect(layer, &dsc, x0, y0, ICON_LINE, h);
    icon_rect(layer, &dsc, x0 + span_w, y0, ICON_LINE, h);

    if (ic->snap) {
        icon_rect(layer, &dsc, x0 + ic->c * (w - SNAP_W) / 2,
                  y0 + ic->r * (h - SNAP_H) / 2, SNAP_W, SNAP_H);
    } else if (ic->c != NO_TILE) {
        const int left = ic->c * span_w / ic->cols, right  = (ic->c + 1) * span_w / ic->cols;
        const int top  = ic->r * span_h / ic->rows, bottom = (ic->r + 1) * span_h / ic->rows;
        icon_rect(layer, &dsc, x0 + left, y0 + top,
                  right - left + ICON_LINE, bottom - top + ICON_LINE);
    }
}

static void build_ui(void) {
    lv_obj_t *scr = lv_scr_act();
    lv_obj_set_style_bg_color(scr, COL_BG, 0);
    lv_obj_set_style_pad_all(scr, 6, 0);
    lv_obj_clear_flag(scr, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_clean(scr); // no-op on first build; deletes the old grid on a layout switch

    static lv_coord_t col_dsc[N_COLS + 1];
    static lv_coord_t row_dsc[N_ROWS + 1];
    for (int i = 0; i < N_COLS; i++) col_dsc[i] = LV_GRID_FR(1);
    col_dsc[N_COLS] = LV_GRID_TEMPLATE_LAST;
    for (int i = 0; i < N_ROWS; i++) row_dsc[i] = LV_GRID_FR(1);
    row_dsc[N_ROWS] = LV_GRID_TEMPLATE_LAST;

    lv_obj_t *grid = lv_obj_create(scr);
    lv_obj_set_size(grid, LV_PCT(100), LV_PCT(100));
    lv_obj_set_grid_dsc_array(grid, col_dsc, row_dsc);
    lv_obj_set_style_bg_opa(grid, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(grid, 0, 0);
    lv_obj_set_style_pad_all(grid, 0, 0);
    lv_obj_set_style_pad_gap(grid, 4, 0);
    lv_obj_clear_flag(grid, LV_OBJ_FLAG_SCROLLABLE);

    for (int row = 0; row < N_ROWS; row++) {
        for (int col = 0; col < N_COLS; col++) {
            const bool combo = (g_layout == COMBO_LAYOUT);
            static const IconSpec NINTHS_ICON = TILE(3, K_F10, 3, 3, NO_TILE, 0);
            const bool icons = (g_layout == ICON_LAYOUT) || combo;
            const CellSpec &spec = GRID[row][col]; // text (layouts 0 and 2)
            // Short-press keystroke: by position, except on layout 1.
            const int key_set = (g_layout == ICON_LAYOUT) ? 1 : 0;
            const int key_row = key_set ? ICONS[row][col].key_row : row;
            const int key_col = key_set ? ICONS[row][col].key_col : col;
            // Colors follow the icon's key wherever an icon is drawn.
            const int color_set = icons ? 1 : 0;
            const int color_col = icons ? ICONS[row][col].key_col : col;

            lv_obj_t *cell = lv_obj_create(grid);
            lv_obj_set_grid_cell(cell, LV_GRID_ALIGN_STRETCH, col, 1, LV_GRID_ALIGN_STRETCH, row, 1);
            // Color follows the F-key (same as the column except on icon cells).
            lv_color_t base = lv_color_hex(COL_FILL_HEX[color_set][color_col]);
            lv_color_t txt  = COL_DARK_TEXT[color_set][color_col] ? lv_color_black() : lv_color_white();
            // Blank cells are NOT dimmed: they send a keystroke like any other,
            // so they get the same full column color, just with no label.
            lv_color_t fill = base;
            lv_color_t brd  = lv_color_mix(lv_color_white(), base, 60);
            lv_color_t cyc_col  = txt;
            lv_color_t fkey_col = txt;
            lv_opa_t cyc_opa  = LV_OPA_80;
            lv_opa_t fkey_opa = LV_OPA_70;
            if (g_theme != THEME_COLOR) {
                const MonoPalette &pal = MONO_PALETTES[g_theme];
                fill = lv_color_hex(pal.cell);
                brd  = lv_color_hex(pal.border);
                txt  = lv_color_hex(pal.text);
                cyc_col  = lv_color_hex(pal.text_dim);
                fkey_col = lv_color_hex(pal.fkey);
                cyc_opa = fkey_opa = LV_OPA_COVER;
            }
            CELL_CTX[row][col].fill = fill;
            CELL_CTX[row][col].border = brd;
            lv_obj_set_style_bg_color(cell, fill, 0);
            lv_obj_set_style_bg_opa(cell, LV_OPA_COVER, 0);
            lv_obj_set_style_border_color(cell, brd, 0);
            lv_obj_set_style_border_width(cell, 2, 0);
            lv_obj_set_style_radius(cell, 8, 0);
            lv_obj_set_style_pad_all(cell, 6, 0);
            lv_obj_clear_flag(cell, LV_OBJ_FLAG_SCROLLABLE);
            lv_obj_add_flag(cell, LV_OBJ_FLAG_CLICKABLE);

            lv_obj_t *content = nullptr;
            if (icons) {
                content = lv_obj_create(cell);
                lv_obj_remove_style_all(content);
                lv_obj_set_size(content, ICON_W, ICON_H);
                lv_obj_set_style_text_color(content, txt, 0);
                lv_obj_clear_flag(content, LV_OBJ_FLAG_CLICKABLE);
                lv_obj_clear_flag(content, LV_OBJ_FLAG_SCROLLABLE);
                lv_obj_align(content, LV_ALIGN_TOP_MID, 0, combo ? 2 : 8);
                // The combined layout's top-row middle three act on a plain
                // press, unlike the rest: their icons fill the cell to show it.
                if (combo && row == 0 && col >= 2 && col <= 4) {
                    lv_obj_set_size(content, LV_PCT(100), LV_PCT(100));
                    lv_obj_center(content);
                }
                lv_obj_add_event_cb(content, icon_draw_cb, LV_EVENT_DRAW_MAIN,
                                    (void *)((combo && row == 0 && col == 3) ? &NINTHS_ICON : &ICONS[row][col]));
                if (combo && spec.line_count > 0) {
                    // Layout 0's label on one line under the icon.
                    char buf[40];
                    snprintf(buf, sizeof(buf), "%s%s%s%s%s", spec.lines[0],
                             spec.line_count > 1 ? " " : "",
                             spec.line_count > 1 ? spec.lines[1] : "",
                             strcmp(spec.tag, "(list)") == 0 ? " " : "",
                             strcmp(spec.tag, "(list)") == 0 ? spec.tag : "");
                    lv_obj_t *name = lv_label_create(cell);
                    lv_label_set_text(name, buf);
                    lv_obj_set_style_text_font(name, strlen(buf) > 9 ? &lv_font_montserrat_14
                                                                     : &lv_font_montserrat_20, 0);
                    lv_obj_set_style_text_color(name, txt, 0);
                    lv_obj_clear_flag(name, LV_OBJ_FLAG_CLICKABLE);
                    lv_obj_align(name, LV_ALIGN_BOTTOM_MID, 0, 0);
                }
            } else if (spec.line_count > 0) {
                char buf[80];
                buf[0] = '\0';
                for (int i = 0; i < spec.line_count; i++) {
                    if (i > 0) strcat(buf, "\n");
                    strcat(buf, spec.lines[i]);
                }
                content = lv_label_create(cell);
                lv_label_set_text(content, buf);
                // 24px clipped "Terminal"/"Firefox" (8-letter words) once
                // switched to left-align -- centered had been quietly
                // clipping the same overflow symmetrically on both sides,
                // which read as "barely fits" rather than obviously broken.
                // Dropped to 20px, plus an explicit width + LONG_DOT as a
                // safety net so any future long word truncates visibly
                // ("Termin...") instead of silently cutting off mid-letter.
                lv_obj_set_style_text_font(content, &lv_font_montserrat_20, 0);
                lv_obj_set_style_text_color(content, txt, 0);
                lv_obj_set_style_text_align(content, LV_TEXT_ALIGN_LEFT, 0);
                lv_obj_set_style_text_line_space(content, 2, 0);
                lv_obj_clear_flag(content, LV_OBJ_FLAG_CLICKABLE);
                lv_label_set_long_mode(content, LV_LABEL_LONG_DOT); // needs BOTH width and height set to truncate instead of wrap/overflow
                lv_obj_set_width(content, LV_PCT(96));
                lv_obj_set_height(content, 50); // room for the one 2-line cell ("open"/"term"); single-line cells just have headroom
                // Flush top-left, per 2026-09-16 feedback that centered text
                // felt busy against the bottom-right F-key corner -- top-left
                // content vs. bottom-right reference reads cleaner as a pair.
                lv_obj_align(content, LV_ALIGN_TOP_LEFT, 2, 0);
            }

            if (!icons && spec.tag != nullptr && spec.tag[0] != '\0') {
                lv_obj_t *cyc = lv_label_create(cell);
                lv_label_set_text(cyc, spec.tag);
                lv_obj_set_style_text_font(cyc, &lv_font_montserrat_14, 0);
                lv_obj_set_style_text_color(cyc, cyc_col, 0);
                lv_obj_set_style_text_opa(cyc, cyc_opa, 0);
                lv_obj_clear_flag(cyc, LV_OBJ_FLAG_CLICKABLE);
                lv_obj_align(cyc, LV_ALIGN_TOP_LEFT, 2, 32);
            }

            if (!combo) {
                // Corner reference: modifier tag + F-key together (e.g. "^Sh F10"),
                // or the bare F-key alone for the no-modifier row. Blank cells
                // send their keystroke too, so they get the tag as well.
                lv_obj_t *fkey = lv_label_create(cell);
                char fkey_buf[16];
                if (MOD_TAG[key_row][0] != '\0') {
                    snprintf(fkey_buf, sizeof(fkey_buf), "%s %s", MOD_TAG[key_row], FKEYS[key_set][key_col]);
                } else {
                    snprintf(fkey_buf, sizeof(fkey_buf), "%s", FKEYS[key_set][key_col]);
                }
                lv_label_set_text(fkey, fkey_buf);
                lv_obj_set_style_text_font(fkey, &lv_font_montserrat_14, 0);
                lv_obj_set_style_text_color(fkey, fkey_col, 0);
                lv_obj_set_style_text_opa(fkey, fkey_opa, 0);
                lv_obj_clear_flag(fkey, LV_OBJ_FLAG_CLICKABLE);
                lv_obj_align(fkey, LV_ALIGN_BOTTOM_RIGHT, -4, -3);
            }

            CELL_CTX[row][col].content = content;
            CELL_CTX[row][col].row = row;
            CELL_CTX[row][col].col = col;
            CELL_CTX[row][col].key_set = key_set;
            CELL_CTX[row][col].key_row = key_row;
            CELL_CTX[row][col].key_col = key_col;
            CELL_CTX[row][col].has_long = combo && !(row == 0 && (col == 2 || col == 4));
            CELL_CTX[row][col].long_row = ICONS[row][col].key_row;
            CELL_CTX[row][col].long_col = ICONS[row][col].key_col;
            lv_obj_add_event_cb(cell, cell_event_cb, LV_EVENT_PRESSED, &CELL_CTX[row][col]);
            lv_obj_add_event_cb(cell, cell_event_cb, LV_EVENT_PRESSING, &CELL_CTX[row][col]);
            lv_obj_add_event_cb(cell, cell_event_cb, LV_EVENT_RELEASED, &CELL_CTX[row][col]);
            lv_obj_add_event_cb(cell, cell_event_cb, LV_EVENT_PRESS_LOST, &CELL_CTX[row][col]);
        }
    }
}

// ---- Ninths pop-up (combined layout) ----
// A full-screen 3x3. Tap a square: sends that ninth and closes. Hold a square
// LONG_PRESS_MS or more: closes without sending. Column = F9/F10/F11; row =
// Ctrl (top), Shift (middle), plain (bottom).
static const IconSpec NINTH_ICONS[3][3] = {
    {TILE(1, K_F9, 3, 3, 0, 0), TILE(1, K_F10, 3, 3, 1, 0), TILE(1, K_F11, 3, 3, 2, 0)},
    {TILE(2, K_F9, 3, 3, 0, 1), TILE(2, K_F10, 3, 3, 1, 1), TILE(2, K_F11, 3, 3, 2, 1)},
    {TILE(3, K_F9, 3, 3, 0, 2), TILE(3, K_F10, 3, 3, 1, 2), TILE(3, K_F11, 3, 3, 2, 2)},
};

static void ninth_event_cb(lv_event_t *e) {
    lv_obj_t *cell = (lv_obj_t *)lv_event_get_target(e);
    lv_event_code_t code = lv_event_get_code(e);
    const IconSpec *ic = (const IconSpec *)lv_event_get_user_data(e);
    if (code == LV_EVENT_PRESSED) {
        g_press_ms = millis();
        lv_obj_set_style_border_width(cell, 6, 0);
    } else if (code == LV_EVENT_PRESSING) {
        if (millis() - g_press_ms >= LONG_PRESS_MS)
            lv_obj_set_style_border_color(cell, lv_color_hex(0xFF3B30), 0); // release = cancel
    } else if (code == LV_EVENT_RELEASED) {
        if (millis() - g_press_ms < LONG_PRESS_MS) {
            send_chord(ROW_CTRL[ic->key_row], ROW_SHIFT[ic->key_row], false,
                       FKEY_CODES[1][ic->key_col]);
        }
        lv_async_call(rebuild_ui_async, nullptr);
    } else if (code == LV_EVENT_PRESS_LOST) {
        lv_obj_set_style_border_width(cell, 2, 0);
    }
}

static void show_ninths_async(void *) {
    lv_obj_t *scr = lv_scr_act();
    lv_obj_clean(scr);

    static lv_coord_t dsc[] = {LV_GRID_FR(1), LV_GRID_FR(1), LV_GRID_FR(1), LV_GRID_TEMPLATE_LAST};
    lv_obj_t *grid = lv_obj_create(scr);
    lv_obj_set_size(grid, LV_PCT(100), LV_PCT(100));
    lv_obj_set_grid_dsc_array(grid, dsc, dsc);
    lv_obj_set_style_bg_opa(grid, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(grid, 0, 0);
    lv_obj_set_style_pad_all(grid, 0, 0);
    lv_obj_set_style_pad_gap(grid, 6, 0);
    lv_obj_clear_flag(grid, LV_OBJ_FLAG_SCROLLABLE);

    lv_color_t fill = lv_color_hex(COL_FILL_HEX[1][K_F10]);
    lv_color_t brd  = lv_color_mix(lv_color_white(), fill, 60);
    lv_color_t txt  = lv_color_white();
    if (g_theme != THEME_COLOR) {
        const MonoPalette &pal = MONO_PALETTES[g_theme];
        fill = lv_color_hex(pal.cell);
        brd  = lv_color_hex(pal.border);
        txt  = lv_color_hex(pal.text);
    }

    for (int row = 0; row < 3; row++) {
        for (int col = 0; col < 3; col++) {
            const IconSpec *ic = &NINTH_ICONS[row][col];
            lv_obj_t *cell = lv_obj_create(grid);
            lv_obj_set_grid_cell(cell, LV_GRID_ALIGN_STRETCH, col, 1, LV_GRID_ALIGN_STRETCH, row, 1);
            lv_obj_set_style_bg_color(cell, fill, 0);
            lv_obj_set_style_bg_opa(cell, LV_OPA_COVER, 0);
            lv_obj_set_style_border_color(cell, brd, 0);
            lv_obj_set_style_border_width(cell, 2, 0);
            lv_obj_set_style_radius(cell, 8, 0);
            lv_obj_set_style_pad_all(cell, 0, 0);
            lv_obj_clear_flag(cell, LV_OBJ_FLAG_SCROLLABLE);
            lv_obj_add_flag(cell, LV_OBJ_FLAG_CLICKABLE);

            lv_obj_t *icon = lv_obj_create(cell);
            lv_obj_remove_style_all(icon);
            lv_obj_set_size(icon, 152, 98);
            lv_obj_set_style_text_color(icon, txt, 0);
            lv_obj_clear_flag(icon, LV_OBJ_FLAG_CLICKABLE);
            lv_obj_center(icon);
            lv_obj_add_event_cb(icon, icon_draw_cb, LV_EVENT_DRAW_MAIN, (void *)ic);

            lv_obj_add_event_cb(cell, ninth_event_cb, LV_EVENT_PRESSED, (void *)ic);
            lv_obj_add_event_cb(cell, ninth_event_cb, LV_EVENT_PRESSING, (void *)ic);
            lv_obj_add_event_cb(cell, ninth_event_cb, LV_EVENT_RELEASED, (void *)ic);
            lv_obj_add_event_cb(cell, ninth_event_cb, LV_EVENT_PRESS_LOST, (void *)ic);
        }
    }
}

void setup()
{
    Serial.begin(115200);

    // HID keyboard + Serial console as one composite USB device. Order
    // matters: register every interface (Serial's CDC is already implicit
    // via CDCOnBoot=cdc, Keyboard needs an explicit begin()) before the
    // single USB.begin() that finalizes the descriptor and starts the stack.
    Keyboard.begin();
    USB.begin();

    Serial.println("ESP-FUNCTIONKEYS start");

    {
        Preferences prefs;
        prefs.begin("fkeys", false); // rw so the namespace is created on first boot
        uint8_t saved = prefs.getUChar("theme", THEME_COLOR);
        g_theme = (saved < THEME_COUNT) ? (Theme)saved : THEME_COLOR; // guard against a stale/garbage value
        // Layout survives only the theme-change reboot: read it, then erase.
        uint8_t lay = prefs.getUChar("layout", COMBO_LAYOUT);
        g_layout = (lay < LAYOUT_COUNT) ? lay : COMBO_LAYOUT;
        prefs.remove("layout");
        prefs.end();
        Serial.printf("Theme: %d, layout: %d\n", (int)g_theme, g_layout);
    }

    Board *board = new Board();
    if ((board == nullptr) || !board->init()) {
        Serial.println("Board init failed");
        while (true) {
            delay(1000);
        }
    }

    const esp_lv_adapter_rotation_t rotation = ESP_LV_ADAPTER_ROTATE_0;
    const esp_lv_adapter_tear_avoid_mode_t tear_mode = ESP_LV_ADAPTER_TEAR_AVOID_MODE_DEFAULT_RGB;
    const uint8_t frame_buffer_count = esp_lv_adapter_get_required_frame_buffer_count(tear_mode, rotation);

    LCD *lcd = board->getLCD();
    if (lcd == nullptr) {
        Serial.println("LCD device is not available");
        while (true) {
            delay(1000);
        }
    }
    auto *lcd_bus = lcd->getBus();
    if (lcd_bus->getBasicAttributes().type == ESP_PANEL_BUS_TYPE_RGB) {
        lcd->configFrameBufferNumber(frame_buffer_count);
        static_cast<BusRGB *>(lcd_bus)->configRGB_BounceBufferSize(lcd->getFrameWidth() * 20);
    }

    assert(board->begin());

    esp_lv_adapter_config_t adapter_config = ESP_LV_ADAPTER_DEFAULT_CONFIG();
    adapter_config.task_stack_size = 12 * 1024;
    adapter_config.task_priority = 2;
    adapter_config.task_core_id = ARDUINO_RUNNING_CORE;
    ESP_ERROR_CHECK(esp_lv_adapter_init(&adapter_config));

    esp_lv_adapter_display_config_t disp_config = ESP_LV_ADAPTER_DISPLAY_RGB_DEFAULT_CONFIG(
        lcd, lcd->getFrameWidth(), lcd->getFrameHeight(), rotation
    );
    disp_config.profile.use_psram = true;

    lv_display_t *disp = esp_lv_adapter_register_display(&disp_config);
    assert(disp != nullptr);

    if (board->getTouch() != nullptr) {
        esp_lv_adapter_touch_config_t touch_config = ESP_LV_ADAPTER_TOUCH_DEFAULT_CONFIG(disp, board->getTouch());
        lv_indev_t *touch = esp_lv_adapter_register_touch(&touch_config);
        assert(touch != nullptr);
    }

    ESP_ERROR_CHECK(esp_lv_adapter_start());

    ESP_ERROR_CHECK(esp_lv_adapter_lock(-1));
    build_ui();
    esp_lv_adapter_unlock();

    Serial.println("ESP-FUNCTIONKEYS ready");
}

void loop()
{
    delay(1000);
}
