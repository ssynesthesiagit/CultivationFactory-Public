# Design

The Character Factory looks like a lacquered cabinet. A solid lacquer column holds the menu; the page beside it is
quiet, dark and warm; one inlaid strip of mother-of-pearl shows where you are. The inlay appears in a few chosen places,
listed under Ornament, and is done well there. Forms, lists, tables and rules text stay plain.

Colours, font names and the size and spacing scales live only in `APP/static/themes.css`. Components live in
`APP/static/styles.css`; the pop-out sheet, the map editor and the Story have their own small sheets on the same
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

- The rail colour belongs to the menu and to the name plate of a character. Do not use it for buttons or warnings.
- Accent means "act here" or "you are here". Gold means "needs attention", red an error, green ready.
- Text is at least 4.5:1 on its background; field and focus outlines at least 3:1.

## Ornament

One idea in four materials: a picture cut from small pieces of shell and set into lacquer. Night Lacquer has mountains
under a moon, Celestial a star map with the Big Dipper, Ember three rising plumes, Classic light bamboo.

The drawings are SVG masks, so they carry only a shape; the look's shell gradient gives the colour. All of it is tokens in
`themes.css`:

| Token | What it is |
| --- | --- |
| `--cf-shell`, `--cf-rail-shell` | the shell gradient, for the page and for the lacquer |
| `--cf-scene` | the look's picture |
| `--cf-rule` | the look's band under a page title |
| `--cf-gate` | the gate, the same in every look |
| `--cf-lacquer` | the soft light on the lacquer, laid over `rail` |

Where it goes, and nowhere else:

- The foot of the menu column: the picture, in windows at least 820 px tall.
- Under a page title: the band.
- The Story's first page: the gate with the look's picture inside it. An empty Character Sheets page: the gate.
- A character's name plate, the pop-out sheet and the map editor: lacquer with a thin shell edge below.
- The portrait and the selected character card: a thin shell frame.
- The style cards in Settings: each look's own picture.

Text never sits on a drawing. A new look needs its own `--cf-scene`, `--cf-rule` and shell gradients, and no new CSS.

## Type

- Display face (`--cf-font-display`; Noto Serif Display in Night Lacquer and Classic): page titles, character names, the brand,
  step numbers and a character's key numbers. It is cut for large sizes, so never below `--text-xl`. Numbers use lining figures.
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
- **Character card:** name, state, date, then text actions. The selected card gets the shell frame.
- **Sheet:** name and facts on a lacquer plate on top, portrait, key numbers and section list on the left, one section on the right.
- **Icons:** inline SVG symbols from `index.html`, never emoji.
- **Motion:** an answer to a click: light crosses the menu strip once, a button sinks by one pixel. The one exception is the
  Story's first page, where the gate and its picture fade in once. Nothing loops, and all of it is off under Reduce motion.

## The Story

The same cabinet, opened to read. The words are the page; everything else stays at the edge.

- **The lacquer column** holds the place's name and the twelve double-hours from dawn to dawn. The shell strip marks the hour
  it is now, and a bell waits at the foot until the trial. On a phone the column becomes a bar with place and time.
- **The slip.** A new character is a candidate's paper slip in the look's `rail-active` colour, with the name in brush
  characters down the torn edge. Starting the life stamps it. It is the one bright sheet in the Story.
- **Brush characters** use LXGW WenKai TC Bold ("Clerk"), cut down to the characters names can use. For names, hours and seals only.
- **Passages** use the body face at `--text-md`, 42rem wide. The player's own words are indented in the accent colour. Names of
  people, places and things are dotted underlines that open a card beside the story.
- **Small print** (money, items, promises, rolls) sits between passages as one muted line. A roll shows its die and what was needed.
- **Beside the story**: You, Here and Journal. On a phone they are a bar at the bottom that opens a full sheet.
