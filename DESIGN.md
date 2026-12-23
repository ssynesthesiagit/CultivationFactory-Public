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
- **Fight sheet** (the pop-out): name plate, key numbers, one line of resources and conditions, the turn strip, then the
  abilities. Checks and skills stand beside them; under 860 px they get a tab. See the next section.
- **Icons:** inline SVG symbols from `index.html`, never emoji.
- **Motion:** an answer to a click: light crosses the menu strip once, a button sinks by one pixel. The one exception is the
  Story's first page, where the gate and its picture fade in once. Nothing loops, and all of it is off under Reduce motion.

## Showing a character in a fight

One set of rules for every place that shows a character's abilities. `entries.js` reads the server's buttons,
`character-sheet.js` draws them, `live-state.js` reads the creature's state in the fight, `sheet-tips.js` holds the words of the cards.

- **Name:** the server's label. One ability is one entry; its ways (thrown, longer reach, an added Talent) are buttons
  inside it, and copies of one weapon are one entry marked ×2.
- **Versions:** an ability with several choices that can each be improved (a Wind Lash with an added Talent) asks for the version
  first, in one list on its card; the choices and the numbers below follow it. An improvement that stays set is one switch for the
  whole ability, never one per choice.
- **Order:** Attacks, Actions, Bonus Actions, Reactions, No action, Combos. Inside a section the server's order
  (`_button_rank` in combat/tabletop.py): Attacks start with the weapon the character starts a fight holding, then its own strikes,
  then weapons to draw, Unarmed Strike, improvised weapons; elsewhere the character's own abilities, then what everybody can do. On the character's turn what can be used stands first; the rest waits in one closed line per section.
  A weapon that can only be drawn or stowed, or an ability whose options alone can still change, waits there too.
- **Facts:** to hit, save, damage, range, area, attacks, cost, always in that order. The action type is written only where
  the section does not already say it.
- **Automation:** a card says "Not automated" only when the table runs nothing of the ability. Which lines of the others are
  skipped stands in the hover card.
- **Action types:** Action, Bonus Action, Reaction, No action, Free, Move. No other words for them.
- **Uses left:** numbers, as "2/3" on the resource and "1 of 2 attacks left" on the attack. The turn strip shows what is left of the
  turn; between turns it shows the Reaction alone.
- **Greyed:** only when the ability cannot be used now, and then its reason is written on it or on the line that holds
  it. The server's reason first; then "already used this turn"; then "press it to see why". On another creature's turn
  nothing is greyed one by one: the turn strip says it once.
- **Click:** uses it. The table asks for a target. An Attack action with several attacks first asks how to spend them.
- **Hover card:** the ability's one rules card from the game's data, with the reason on top when it is greyed. Hover, keyboard
  focus and, on touch, the small "i" open the same card.
- **A change redraws only what it changed.**
- **On the table** the bar under the board, the panel of the chosen creature and the pop-out are the same sheet; items keep their own
  panel. Moving, aiming and heights belong to the table and stand beside the turn strip.
- **On a phone** (`/play`) nothing covers the map while a square or a target is asked: the sheet and the questions stand
  under it, and what can be tapped is lit on it. In a question the answers stand above the long rules text.
- **Outside a fight** the Character Sheets page and the builder show the same page (`/tabletop/sheet`) in a frame. What a
  character is made of stands on it; only the Game Master notes, saving and exports are beside it.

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
