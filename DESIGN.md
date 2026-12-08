# DESIGN.md: PixelPane

How PixelPane looks, written for agents. Every value below is read from the code and names its file. `DECISIONS.md` outranks this file; when they disagree, DECISIONS.md wins and this file gets fixed.

PixelPane has two surfaces: the **board** (a 32×32 LED panel behind a two-way mirror) and the **web pages** that control it (Control, Draw, Animate, GIFs, Settings, served by the Pi). The pages are designed to look like the board.

## 1. Overview

**The board** is a dark mirror until its lights come on: pixel art on true black, drawn in bitmap fonts, one lamp per pixel. Most of the time it shows ambient scenes; only a few things interrupt it (ON AIR, a notification), so an interruption still means something (`README.md`).

**The pages** use the "lit pixels" look (`DECISIONS.md`, 2026-11-18): the page is the panel. True black like an unlit LED, white type, and exactly one color, `--live`, which is whatever the board is showing right now. When the scene changes, the page re-tints (`pixelpane/static/app.css` header comment, `pixelpane/livecolor.py`).

It is not a terminal window (the old look, removed 2026-11-18), not a card-and-chip dashboard, and not a multi-color UI: sections sit on the page with spacing and a heading, no boxes (`app.css`, "sections sit on the page").

## 2. Colors

### Web pages: dark theme (default)

Tokens in `:root`, `pixelpane/static/app.css`. The board sets `data-theme` (`dark`, `light`, `auto`) on `<html>` from `config.ui.theme` (`pixelpane/web.py`, `page()`); the shipped default is `dark` (`pixelpane/default_config.json`).

| Token | Hex | Role |
|---|---|---|
| `--bg` | `#000000` | Page, buttons, dialogs |
| `--surface` | `#1a1a1a` | Inputs, selects, textareas, current playlist row, logs, picked GIF |
| `--line` | `#6b6b6b` | Button and input borders |
| `--line-soft` | `#2e2e2e` | Dialog border, rule/item left rule, disabled pager border |
| `--text` | `#f4f4f4` | Body text |
| `--bright` | `#ffffff` | Headings, brand, plugin names, active nav, toast background |
| `--dim` | `#a3a3a3` | Labels, help text, inactive nav, status words |
| `--dot-off` | `#151515` | Unlit lamps in the LED title and progress bar |
| `--live` | `#ff9a2e` until the board reports a color | The one color: primary button fill, brand dot, active nav underline, links, progress fill, current item |
| `--on-live` | `#000000` | Text on a `--live` fill |
| `--live-ink` | `var(--live)` | `--live` used as text or a thin line |
| `--focus` | `#ffffff` | Focus ring |
| `--danger` | `#ff7a6b` | Errors, armed (confirm) buttons, log errors |
| `--warn` | `#ffc04d` | Warnings, unsaved changes |
| `--ok` | `#5ee08a` | "Live" status, saved-draft dot |
| Dialog backdrop | `#000000cc` | Solid dim behind a modal |
| Drawing grid | `#ffffff1a` | One-pixel grid over the Draw canvas |

### Web pages: light theme

`:root[data-theme="light"]`, and `data-theme="auto"` under `prefers-color-scheme: light` (`app.css`): `--bg #ffffff`, `--surface #f0f0f0`, `--line #767676`, `--line-soft #dcdcdc`, `--text #141414`, `--bright #000000`, `--dim #555555`, `--dot-off #e4e4e4`, `--focus #000000`, `--danger #b42318`, `--warn #8a5a00`, `--ok #1e7a3c`. `--live-ink` becomes `color-mix(in srgb, var(--live) 50%, black)` so the live color still reads as text on white. The browser bar color is `#000000` dark, `#ffffff` light (`THEME_COLOR` in `web.py`).

### Where `--live` comes from

The server samples the most vivid color on the board's current frame (`art_palette`), lightens it toward white until black text on it passes 4.5:1, and holds it for the whole scene (`livecolor.py`). When the board is off or shows nothing colorful, it uses the Appearance setting `ui.accent` (default `#ff9a2e`, the same in `default_config.json`, `LIVE_DEFAULT`, `settings.js` and `app.css`; `tests/test_live_color.py` fails if they drift), lightened the same way. The first `--live` is written into the page by the server in a nonced `<style>` so it paints in the right color at once (`web.py`, `page()`); after that every poll updates it (`applyLive` in `pixelpane/static/common.js`).

**Accent rationing:** `--live` is the only color. Filled `--live` is for the one primary action in an area (`button.on`: Skip, Save playlist, Save); everything else uses it only as ink (links, the active nav underline, the current item). Switches use a white outline, not `--live` (`app.css`, "switches").

### Brand mark

A 15×15 pixel window: a light frame `#e2e8f0` at 90%, four panes in a gradient of joekarlsson.com's colors, peach `#fdae84`, pink `#f9a8d4`, lavender `#c4b5fd`, teal `#8bcbc8`, a glass reflection band and a white sparkle (`tools/make-brand.py`, `pixelpane/static/logo-mark.svg`). In the page header the brand is the word "PixelPane" with a 12 px round dot in `--live-ink` (`.brand a::before`), not the mark.

### The board

Scenes pick their own colors per scene; the shared ones live in `pixelpane/kit.py` and the plugins:

| Name | RGB | Role | Source |
|---|---|---|---|
| Off | `(0, 0, 0)` | Every scene's background (`gfx.blank()`), unlit lamp | `pixelpane/gfx.py` |
| Time of day | night `(140, 20, 10)`, morning `(255, 190, 90)`, day `(220, 235, 255)`, evening `(255, 140, 40)` | Clock and text color by hour: warm morning, white day, amber evening, dim red after 22:00 | `kit.time_color` |
| Severity 0-5 | `(60, 220, 90)` `(250, 204, 21)` `(255, 140, 40)` `(248, 70, 70)` `(190, 80, 255)` `(235, 50, 120)` | How bad a reading is (air quality, CO2) | `kit.SEVERITY` |
| Temperature | cold `(90, 160, 255)`, comfy `(60, 220, 170)`, hot `(255, 60, 40)`; comfy 68-76 °F | Temperature readings | `kit.temp_color` |
| ON AIR | frame `(255, 30, 30)` pulsing, second word `(255, 40, 40)`, first word white | ON AIR mode | `pixelpane/plugins/alerts.py` |
| Notification | `#ffffff` default, or the color sent | Notification text and frame | `alerts.py` defaults |
| Message | `#ffcc00` default | Message mode text | `alerts.py` |

Brightness is 1-100, default 60 (`default_config.json`); behind a two-way mirror 50-70 looks right indoors (`docs/HARDWARE.md`).

## 3. Typography

### Web pages

One family, Mona Sans, self-hosted as a variable woff2 (weights 400-800) at `/static/fonts/mona-sans-latin.0a047cf9.woff2`, `font-display: swap`, preloaded in every page's `<head>`. A metric-matched fallback ("Mona Sans Fallback": local Arial, `size-adjust: 102.79%`, ascent 106.04%, descent 31.13%) keeps text from moving when the font arrives. Code only uses `ui-monospace, Menlo, Consolas, monospace` (`app.css`).

Scale tokens: `--fs-xs .75rem`, `--fs-s .875rem`, `--fs-m 1rem`, `--fs-l 1.25rem` (`app.css`).

| Role | Font | Size | Weight | Line height | Where |
|---|---|---|---|---|---|
| Body | Mona Sans | 1rem | 400 | 1.55 | `body` |
| Brand | Mona Sans | 1.25rem | 800 | 1 | Header wordmark |
| Section heading | Mona Sans | 1.25rem | 800 | 1.3 | `section > h2:first-child` |
| Sub-heading | Mona Sans | 1rem | 600 | 1.3 | `h2`, `h3`, plugin section summaries |
| Dialog title | Mona Sans | 1.25rem | 800 | 1.25 | `dialog h3` |
| Nav link | Mona Sans | 1rem (0.875rem under 370 px) | 600 | 1.55 | Header nav |
| Controls | Mona Sans | 0.875rem (1rem on touch, so iOS doesn't zoom) | 600 buttons, 400 inputs | 1.2 | Buttons, selects, inputs |
| Labels, help, status | Mona Sans | 0.875rem (1rem help text on touch) | 400 | inherited | `label`, `.stat`, `.pill`, `small` |
| Toast | Mona Sans | 0.875rem | 600 | 1.3 | `#toast` |
| GIF button | Mona Sans | 0.75rem | 600 | 1.2 | GIF card actions |
| Logs, ids | Monospace | 0.875rem / 0.75rem | 400 | inherited | `.logs`, `.pmeta .mono` |

Numbers that tick in place use `font-variant-numeric: tabular-nums` (status line, brightness value, progress counters); static values don't, because Mona Sans's tabular zero is slashed (`app.css`, `.facts dd`).

**The LED title.** On the Control page the current scene's name is drawn as round lamps in the board's own 5×7 font: each glyph 5×7 dots on an 8-unit cell, dot radius 0.4 cell, lit dots in `--live-ink`, unlit in `--dot-off`, in an SVG with a fixed `viewBox="0 0 560 120"` (two lines of 14 letters; longer names wrap, then cut with "...") so its height never changes (`drawLed` in `pixelpane/static/app.js`, glyphs in `pixelpane/static/led5x7.js`, generated by `tools/make-led-font.py`).

### The board

Bitmap BDF fonts in `pixelpane/fonts/`, Latin-1 only (other characters are folded to a look-alike or dropped, `gfx.plain`):

| Font | Cell height | Used for |
|---|---|---|
| `tom-thumb` | 6 | Most small text (the most used font across plugins) |
| `4x6` | 6 | Tight labels |
| `5x7` | 7 | The default (`gfx.text`), scrolling messages |
| `5x8` | 8 | Shipped, not used by the built-in plugins |
| `6x10` | 10 | Big words: ON AIR, clock digits |

Metrics in `FONT_METRICS`, `pixelpane/gfx.py`. Text wider than 32 px scrolls at 18 px/s by default (`kit.scroll_text`). Text over busy art gets a 1 px black outline (`kit.outlined_text`). The logo's Silkscreen and Inter (`tools/fonts/`) are for the rendered logo only, not the pages.

## 4. Layout

### Web pages

- **Column:** header, `main` and footer share one centered column, `max-width: 1040px`, 16 px side padding. `main` is a one-column grid with `--gap: 48px` between sections (36 px under 680 px) (`app.css`).
- **Control page:** `.grid2`, a 440 px preview column beside the controls, 32 px gap; one column under 760 px.
- **Grids:** plugins `auto-fill, minmax(240px, 1fr)`; settings forms `minmax(220px, 1fr)` (300 px for Access); dwell times `minmax(170px, 1fr)`; GIF library cards sized from `--thumb` (default 64 px) plus 32 px (64 px with a mouse, a fixed 170 px minimum on touch).
- **Draw and Animate:** canvas up to 560 px wide beside a 178 px side column with the live board; phones show the canvas first, tools underneath where the thumb is (under 680 px).
- **Spacing:** no scale tokens beyond `--gap`; values used are 4, 6, 8, 10, 12, 14, 16, 18, 20, 24, 32, 48 px.
- **Line length:** body paragraphs cap at 62ch.
- **Settings mini preview:** a 128 px live board fixed 16 px from the bottom-right corner; hidden on phones.

### The board

The panel is 32×32 lamps by default (`panel.cols`/`panel.rows` in `default_config.json`). Every scene draws at 32×32 (`W = H = 32` in `gfx.py`); on a bigger panel (64 wide, or two 64s chained to 128) the frame is scaled up by the largest whole number that fits and centered on black (`compose` in `pixelpane/display.py`). Icons are 8×8 (`kit.animated_icon`). Physically, a 3D-printed light grid makes each LED a crisp square cell behind the mirror (`docs/HARDWARE.md`, `hardware/led-grid.scad`).

The page preview mirrors it: the `<canvas>` is 32×32, scaled with `image-rendering: pixelated`, up to 440 px wide, with a radial-gradient mask on top that cuts every pixel into a round lamp (`.panel::after`, one cell per `calc(100% / 32)`).

## 5. Responsive behavior

All values from `pixelpane/static/app.css`. The pages are used from a phone as much as a laptop, so phones get their own rules.

- **Breakpoints:**
  - 1359 px and under: the Settings mini preview starts closed (`:353`).
  - 760: the Control page's preview-beside-controls `.grid2` stacks to one column (`:80`).
  - 680 (phones): `--gap` drops to 36 px; Draw and Animate show the canvas first with the tools under it where the thumb is (`:373`, `:392`, `:483-490`); the Settings mini preview is hidden so it never covers a field; the Settings section list becomes one row that scrolls sideways (`:494`); the GIF pager drops far pages for a gap (`:231`); the draft view shrinks to 192 px (`:292`).
  - 560: wide settings fields drop to one column (`:183`), plugin metadata stacks (`:363`), the mini preview is 80 px (`:351`).
  - 420 and 370: nav gaps tighten (and links drop to `--fs-s` at 370) so all five links fit one row at 390 and 320 (`:491-492`).
- **Phone (390 and 320 px):** measured headless in Chromium as a touch phone (2026-12-08) on Control, GIFs, Draw, Animate and Settings: no page scrolls sideways at 320, 360, 375, 390, 414 or 430 px. The only things wider than the screen are the two strips meant to scroll on their own: the Animate frame strip (`.strip`, `overflow-x: auto`, `:412`) and the Settings section list. The Control page used to scroll sideways at 360-430 px (the Message and Second line fields spilled past their shared row); fixed 2026-12-08 with `minmax(0, 1fr)` on `.lf.grow` (`:170`) and guarded by a phone test in `tests/frontend/control-page.spec.js`.
- **Wide (2560 px):** header, `main` and footer stop at `max-width: 1040px` and stay centered on the page background (`:52`, `:57`); nothing stretches. The Draw canvas caps at 560 px, the Control preview at 440 px.
- **Touch:** every control takes a tap anywhere in at least 44 x 44 px on a touch screen; desktop is drawn and laid out exactly as before (Joe, 2026-12-08). Under `pointer: coarse` (`:462-479`) buttons, selects, text inputs, nav links, section links and footer links get `min-height: 44px`; nav links also `min-width: 44px`; labels around checkboxes become 44 px rows; range inputs are 44 px tall; color swatches grow from 28 to 44 px; GIF card buttons are 44x44 and the GIF grid widens to a 170 px minimum so play, hide and edit fit; inputs use 16 px text so iOS doesn't zoom on focus; the shift-click hint is hidden (`:221`). With a mouse (`pointer: fine`, `:199`) GIF cards size from `--thumb`. No `(hover: hover)` rules. The GIF pager's page numbers are 44 px wide, so they draw as circles. A Settings form checkbox (an 18 px box whose `<label for>` sits above it on desktop) moves into its label's row, and the label, which toggles it, is a 44 px row. The plugin name links on the Control page need nothing: each link's `::after` covers its whole row (`:188`), which the 44 px On/Off button makes 46 px tall. `tests/frontend/tap-targets.spec.js` taps the edges of a 44 px square on each of them as a 390 px touch phone; no page scrolls sideways at 320 or 390 px.
- **Draw canvas:** the 32x32 grid is a `<canvas>` at `width: 100%` up to 560 px, `image-rendering: pixelated` so cells stay square, with `touch-action: none` (`:394`) so a finger draws instead of scrolling; drawing uses pointer events with pointer capture (`pixelpane/static/draw.js:124-131`). No device pixel ratio handling: the canvas is 32x32 and the browser scales it up pixelated.

## 6. Shapes and depth

- **Radii** (`app.css`): buttons and the toast 22 px (pill); inputs, selects, textareas, playlist rows, logs, the skip link 10 px; GIF cards 12 px; mini preview 14 px; dialogs 16 px; draft thumbnails 6 px; swatches, brand dot and scene thumbnails round.
- **Borders:** 2 px solid `--line` on controls; 1 px on GIF card buttons; 2 px `--line-soft` on dialogs and the mini preview; 3 px left rule in `--line-soft` on schedule rules and plugin items (`--live-ink` on the rule running now).
- **Shadows:** none, except the keyboard cursor on the Draw canvas (`box-shadow: 0 0 0 4px #000` under a 2 px white outline, so it reads on any pixel).
- **Depth:** dialogs are opaque on a solid `#000c` backdrop, no blur.

## 7. Components

### Buttons

| Variant | Rest | Hover | Pressed | Keyboard focus | Disabled |
|---|---|---|---|---|---|
| Default | `--bg` fill, 2 px `--line` border, `--text`, 600 | Border turns `--text` | Scales to 0.97 for 60 ms (motion allowed) | 2 px `--focus` outline, 2 px offset | not styled (only the pager's) |
| Primary `.on` | `--live` fill and border, `--on-live` text | Fill `color-mix(--live 80%, white)`, border transparent | 0.97 scale | Same ring | not styled |
| Switch (`aria-pressed` / `data-switch`) | Transparent, `--dim` text, `--line` border | Border `--text` | 0.97 scale | Same ring | not styled |
| Switch, on | Transparent, `--bright` text and border | Unchanged | 0.97 scale | Same ring | not styled |
| Armed (confirm a destructive action) | `--danger` fill and border, black text | Unchanged | 0.97 scale | Same ring | not styled |
| Busy (`aria-busy="true"`) | Opacity 0.6 after a 150 ms delay, progress cursor | n/a | n/a | Same ring | n/a |
| Pager page | Default; current page `--live-ink` text and border | Default | Default | Same ring | `--dim` text, `--line-soft` border, default cursor |
| Swatch (Draw) | 28 px circle of its color, 2 px `--line` ring (44 px on touch) | Unchanged | 0.97 scale | 2 px `--focus` outline, 3 px offset | n/a |
| Swatch, selected | Same, plus 2 px `--bright` outline, 2 px offset | Unchanged | | | |
| Scene button (Play now) | Default, with a 24 px round pixelated thumbnail of the scene | Default | Default | Same ring | not styled |
| File picker | Styled like a default button | not styled | not styled | Same ring | not styled |

Label swaps (Power: ON / OFF) keep both labels in one grid cell so the button keeps its width; the hidden one fades and blurs 3 px (`.swap`).

### Links and navigation

| Variant | Rest | Hover | Pressed | Keyboard focus | Disabled |
|---|---|---|---|---|---|
| Inline link | `--live-ink`, underlined | not styled | not styled | 2 px `--focus` ring | n/a |
| Nav link | `--dim`, 600, 3 px transparent bottom border | `--text` | not styled | Ring | n/a |
| Nav link, current page | `--bright`, 3 px `--live-ink` underline | Unchanged | | Ring | |
| Footer link | `--dim`, no underline | `--text` | not styled | Ring | n/a |
| Settings section list (`.toc`) | `--dim`, 0.875rem | `--live-ink`, underlined | not styled | Ring | n/a |
| Plugin row (whole row is the link) | Name `--bright` 600, description `--dim` | Name turns `--live-ink` | not styled | 2 px ring around the whole row, 4 px offset | n/a |
| Skip link | Off screen | | | Slides to top-left: `--live` fill, `--on-live` text, 10 px radius | |

### Inputs

| Variant | Rest | Hover | Focus | Disabled / invalid |
|---|---|---|---|---|
| Text, number, select, textarea | `--surface` fill, 2 px `--line`, 10 px radius, 40 px min height (44 on touch) | not styled | 2 px `--focus` ring | not styled; errors show as `.err` text in `--danger` next to the field (`role="alert"`) |
| Range, checkbox | Native, `accent-color: --live-ink` | Native | Ring | Native |
| Color | 48×40 native swatch | Native | Ring | Native |

### Status and feedback

| Component | Look | Source |
|---|---|---|
| Toast | Bottom-center pill, `--bright` fill, `--bg` text, 600; 1.8 s (4 s over 60 characters); errors announced assertively | `#toast`, `toast()` in `common.js` |
| Progress bar | A row of 32 lamps, 12 px tall: `--dot-off` dots, the fill in `--live-ink` glides linearly to the end on the board's own clock | `.bar`, `setBar` in `app.js` |
| Board offline | `main` dims to 35% opacity, grayscale, inert; header says "Board offline" | `.offline main`, `showBoardOffline` |
| Empty GIF library | Centered text across the grid | `.gifs .empty` |
| Loading | Settings sections stay hidden (`aria-busy`) until filled so nothing jumps; the empty GIF grid holds 100svh | `app.css` |
| Status words | Plain `--dim` text, no chips (`.pill` is text, not a pill shape) | `app.css` |

### Cards and lists

| Component | Rest | Hover | Selected / current | Focus | Disabled |
|---|---|---|---|---|---|
| GIF card | Pixelated thumbnail on black, name, category in `--dim` | `--surface` fill only in select mode | Picked: `--surface` fill, 2 px inset `--live-ink` outline; moved category in `--live-ink` | Buttons get the ring | Hidden GIF: thumbnail at 25% opacity |
| Playlist row | 10 px radius, grip in `--dim` | not styled | Current scene: `--surface` fill, name `--live-ink` 600; drop target: 3 px `--live-ink` top border; dragged row at 40% | Buttons get the ring | n/a |
| Schedule rule | 3 px `--line-soft` left rule | not styled | Running now: `--live-ink` rule | Fields get the ring | Off: 75% opacity |
| Draft thumbnail | 56 px on black, 2 px transparent border | not styled | Current: `--live-ink` border; saved: 8 px `--ok` dot | Ring | n/a |
| Animation frame | 48 px pixelated thumb in a 2 px bordered tile | Default button hover | Current: `--live-ink` border and text | Ring | n/a |

### Dialogs

Plugin settings open in a `<dialog>`: `min(580px, 100svw - 32px)` wide, `--bg`, 2 px `--line-soft` border, 16 px radius, 22 px padding, on a `#000c` backdrop. Footer buttons right-aligned.

### The board's scene styles

Notifications come in four styles: classic, banner, burst and ticker (`alerts.py`, `NOTIFY_STYLES` in `web.py`). ON AIR is a pulsing red rounded frame (radius 4, 2 px) with the two words stacked in `6x10`. Every icon animates ("no status screen is ever still", `kit.animated_icon`).

## 8. Motion

Tokens in `:root`, `app.css`:

| Token | Value | Use |
|---|---|---|
| `--ease-enter` | `cubic-bezier(.22, 1, .36, 1)` | Things arriving |
| `--ease-exit` | `cubic-bezier(.3, 0, .6, .6)` | Things leaving |
| `--ease-move` | `cubic-bezier(.65, 0, .35, 1)` | Reordering, folds |
| `--dur-enter` | 220 ms | Dialog, toast, page re-tint, offline dim |
| `--dur-exit` | 160 ms | Dialog and toast leaving |
| `--dur-quick` | 150 ms | Color and label swaps |

What animates: `--live` crossfades over 220 ms when the scene changes (a registered `@property`); dialogs fade and scale from 0.95; the toast fades and rises 8 px (a repeat toast pulses 0.97 to 1 over 180 ms); buttons press to 0.97 in 60 ms; `<details>` folds open over 180 ms (Chromium, `interpolate-size`); playlist rows slide to their new place (`EASE_MOVE`, `app.js`); a section opened from a link flashes a `--live-ink` ring that fades over 1.6 s; the progress bar glides linearly for the scene's remaining seconds. Nothing transitions on first paint (`.preload` class from the server).

Reduced motion (`prefers-reduced-motion: reduce`): with a mouse, every transition is instant and the flash ring is off; with a finger, folds keep a 140 ms fade so a tap still shows something happened; the toast keeps a 160 ms fade; the progress bar jumps instead of gliding; playlist rows fade instead of sliding.

The board animates continuously by design; transitions between scenes come from the `effects` plugin. Room-light dimming (`room_light`) changes brightness, not motion.

## 9. Do's and don'ts

From `DECISIONS.md`:

- **Do** use the "lit pixels" look (option B); the old terminal-window look is gone (2026-11-18).
- **Don't** add an access token to the web UI. It runs on the home network only; Joe asked three times to remove it and hates it. Never bring it back (2026-11-18).
- **Do** make new GIFs highly animated, smooth, colorful and dynamic, on black backgrounds (2026-11-18).
- **Do** show GIF ideas as an HTML mockup page opened for Joe, never as a text list (2026-11-18).
- **Don't** add black spots inside an image when blackening a background; scan every cleaned GIF for them (2026-11-18).
- **Don't** "clean up" the originals Joe kept (the chrome torus, rainbow and neon loops, space teal planet clouds, retrosonic sprint green); rejected cleanups: the Mario one and every spinning-coin one; effects on top of the retro gems didn't help (2026-11-18).
- **Do** build movie GIFs from real film frames brought to life with motion, never a still that only pulses in and out of focus; offer 20 films to pick from, recent ones included (2026-11-18).

Patterns the code avoids on purpose (`app.css` comments):

- No second color: `--live` is the only hue; status colors (`--danger`, `--warn`, `--ok`) only for status.
- No boxes or cards around sections, no chips for status words.
- No translucent colors for hierarchy; opacity appears only for states (dragging, hidden, busy, off, offline), each marked `design-ok`.
- No decorative gradients; the only gradients are the LED dot masks and the drawing grid.
- No blur behind dialogs; no inline styles (the CSP forbids them; the first `--live` comes in a nonced `<style>`).
- No layout shift: fixed-size LED title, label swaps in one grid cell, loading sections held hidden.

## 10. Example prompts

1. "Add a 'Restart board' button to the Settings page's System section: a default PixelPane button (Mona Sans 0.875rem 600, 2 px `--line` border, 22 px radius, 40 px min height, 44 px on touch) that turns `armed` (`--danger` fill) on first click and needs a second click to confirm; show the result in the toast, errors in an `.err` line next to it."
2. "Add a 'Now playing' row under the LED title on the Control page: plain `--dim` text at 0.875rem with tabular numbers for the time, no chip, no new color; if it needs emphasis use `--live-ink`, never a second hue."
3. "Make a new 32×32 board scene for rain: black background, drops in the time-of-day color from `kit.time_color`, any text in `tom-thumb` or `5x7`, scrolling with `kit.scroll_text` if wider than 32 px, and an 8×8 animated icon; it must keep moving (no still frames)."

## 11. Known gaps

- Disabled buttons are not styled anywhere except the GIF pager; inputs have no disabled or invalid style beyond the native one.
- Hover on inline links, playlist rows, the file picker and scene buttons: not styled beyond the default button hover.
- The spacing has no scale; values are picked per rule.
- Board colors are per scene; this file lists only the shared ones in `kit.py` and `alerts.py`, not each plugin's palette.
- Larger panels (64×64, 128×64) are supported in code but scenes still draw at 32×32 and scale up; no scene is designed for the extra pixels.
