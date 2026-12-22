# Design

The Character Factory looks like a lacquered cabinet. A solid lacquer column holds the menu; the page beside it is
quiet, dark and warm; one inlaid strip of mother-of-pearl shows where you are. Everything else stays plain.

Colours, font names and the size and spacing scales live only in `APP/static/themes.css`. Components live in
`APP/static/styles.css`; the pop-out sheet, the map editor and the opening page have their own small sheets on the same
tokens. The fight table, the phone play page and the fight view inside the app (`data-surface="table"`) keep their own
colours and are not part of this system.

## Palette

Each look defines the same `--cf-*` tokens. The main ones:

| Token | Use | Night Lacquer | Celestial | Ember | Classic |
| --- | --- | --- | --- | --- | --- |
| `rail` | menu column | `#8c2a20` | `#2c4a9a` | `#97470f` | `#17604a` |
| `rail-active` | inlaid strip, current page | `#f2e9e1` | `#f0dfb4` | `#f8e4d1` | `#fafcfb` |
| `bg` | page | `#25181a` | `#171a2e` | `#1c1b1b` | `#ecf1ef` |
| `panel` | the one surface level | `#302023` | `#20243d` | `#272524` | `#fafcfb` |
| `text` / `muted` | reading / helper text | `#f2e9e1` / `#cdbdb6` | `#ebe9f2` / `#c1c3da` | `#f1e9e2` / `#cabeb5` | `#17231e` / `#4a5952` |
| `accent` | main action, current step | `#9ccfd1` | `#dfc384` | `#f0a877` | `#17604a` |

- The rail colour belongs to the menu. Do not use it for buttons, warnings or decoration.
- Accent means "act here" or "you are here". Gold means "needs attention", red an error, green ready.
- Text is at least 4.5:1 on its background; field and focus outlines at least 3:1.

## Type

- Display face (`--cf-font-display`; Noto Serif Display in Night Lacquer and Classic): page titles, character names and the brand.
  It is cut for large sizes, so never below `--text-xl`.
- Body face (`--cf-font-body`; Figtree in Night Lacquer): everything else, headings included.
- Scale: `--text-xs` 13, `sm` 15 (body), `md` 18, `lg` 22, `xl` 28, `2xl` 34 px. Phones use 14, 16, 18, 22, 24, 28.
- Sentence case. No small label above a heading, no capitals for style, no letter-spacing. Lines stay under 75 characters.

## Spacing, corners, widths

- Spacing `--space-1` to `--space-7`: 4, 8, 12, 16, 24, 32, 48 px.
- Corners `--cf-radius-sm` 4, `--cf-radius` 6, `--cf-radius-lg` 10 px; full pill only for state badges.
- Breakpoints 1180, 860 and 560 px, nothing else.

## Layout

- Wide: a fixed 232 px menu column on the left, page content left-aligned beside it.
- 860 px and below: the column becomes a bar on top, with the menu as a strip that scrolls sideways.
- The pop-out sheet and the map editor carry the same colour as a band along the top.
- Page: title and one line of help, then the work. Text beside a title only if it is an action.
- One surface level. Groups inside a panel are set apart by space and a thin line, never by a box in a box.

## Components

- **Buttons:** one filled accent button per panel for the main action; outlined for the rest; text only on list cards.
- **Steps:** the numbered builder strip is a real sequence. Phones show the current step's name and the other numbers.
- **Fields:** label above, help below in muted text, 1 px strong outline on a sunken background.
- **Disclosures:** optional or technical detail sits behind one plain triangle line, closed at first.
- **Character card:** name, state, date, then text actions. The selected card gets the accent outline.
- **Sheet:** name and facts on top, portrait, key numbers and section list on the left, one section on the right.
- **Icons:** inline SVG symbols from `index.html`, never emoji.
- **Motion:** only as an answer to a click, and off under Reduce motion.
