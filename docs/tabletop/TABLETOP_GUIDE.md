# The combat table: quick guide (owner 2026-09-25)

The table is at **http://127.0.0.1:8765/tabletop**, or the **Table ↗** link in the Factory's top bar. It is a
local, MapTool/Roll20-style combat table: a grid with your own maps, fog of war, turn-based
play with action buttons, 3D dice and pop-out character sheets. The Factory's rules engine
decides every rule; the table shows the fight, asks the engine for the legal choices, and
animates what happened.

## Start a fight

1. Open the table and press **Fights**.
2. Under **New fight**, pick characters for **Team 1** and **Team 2**. **+ Add fighter** adds
   more per side. For each fighter choose who plays them:
   - **You**: you pick every move with the action buttons.
   - **AI**: the Local AI plays them, following the character's Dao.
3. Choose a **map** (your own maps, or a built-in arena), then press **Create fight**.

Saved fights are listed on the right of the same dialog. Click one to open it, or **Delete** it.
Fights that are already open in the old Combat screen also have an **Open on table ↗**
button there.

## Your turn

- **Move:** the blue squares are where you can move this turn. Hover over one to see the
  path, then click it, or drag your token onto it.
- **Act:** the action bar at the bottom has your character's buttons, grouped as Attacks,
  Actions, Bonus actions, Basic and Combos. Bright buttons are legal right now. Dimmed ones say
  why when you hover: action already used, not enough Qi, or no target in range.
- **Targets:** if an action has more than one legal target, the targets pulse red and the
  line of sight is drawn as you hover. Click a target. For area techniques, click one of the
  orange diamonds; hovering shows the squares it covers. **Esc** cancels.
- **End turn:** the gold button, or **Space**.

## AI turns

When an AI fighter is up, press **Step** to watch one decision, or **▶ Play AI turns** to let
the AI run until it is your turn again (or the fight ends). The **Speed** slider sets the pause
between AI decisions. **Take control** hands that fighter to you from now on. To switch any
fighter between You and AI later, use **Played by** on its mini sheet.

## The map and the view

- **Pan:** drag empty space. **Zoom:** the mouse wheel, or **+** / **−**. **Fit** frames the
  whole map.
- **Full screen:** the ⛶ button or **F**. **Panels** (or **Tab**) hides the side panels so the
  grid gets the whole screen.
- **Fog of war:** **My character's view** (the default: only what the fighters you control can
  see, including anything they summoned; while all of your fighters are down you look through
  your allies' eyes), **Allies' view (shared)** (your whole side's sight combined), **Chosen
  tokens** (what the tokens you pick can see; shift-click to select several), or
  **Off (Game Master view)** (the whole map). Your choice is remembered on this device.
  Enemies outside that vision are hidden, and squares you have already seen stay dimly lit.
  The fog uses exactly the engine's line-of-sight rule, so what you see is what you can
  target.
- **Mini sheet:** click a token. You'll see HP, resources, AC, speed, action/bonus/reaction
  used, conditions and who plays it. Double-click a token, or press **Open full sheet**, to
  pop out its full character sheet.

## Full character sheets

The pop-out sheet looks like a D&D Beyond sheet (ability shields, saves, skills, and tabs for
actions and features) and comes in four themes. It talks to the table: pressing an attack or
technique on the sheet does it on the table when it is that character's turn, and HP,
resources and turn state update live. Skill checks, saves and ability checks roll locally
with the 3D dice and go into the combat log. Custom buttons and combos are made in the
sheet's button editor; see `docs/tabletop/BUTTON_SCHEMA.md`.

## Dice

Every roll the engine makes (attacks, saves, damage) is animated with 3D dice showing the
engine's real numbers. Critical hits glow gold and natural 1s red. **🎲 Dice** turns the
animation off.

## Maps

Open **Maps** on the table, or go to http://127.0.0.1:8765/tabletop/maps.

- **Size:** width × height in squares (6–80 × 6–60; 5 ft each).
- **Walls** (vector shapes):
  - **Rectangle** (R) and **Circle** (C): filled or outline.
  - **Line** (L): straight.
  - **Freeform** (D): draw by dragging.
  - Each wall blocks **sight and movement** (stone, wood) or **sight only** (curtain, mist,
    screen: fighters walk through it but cannot see through).
- **Snap:** walls snap to square corners, half squares, or not at all.
- **Eraser** (E): click a wall to delete it. The wall list on the right also has delete
  buttons.
- **Team 1 / Team 2 start spots** (1 / 2): click squares. Fighters start there, in order.
- **Terrain** (T): paint cover (+2 AC), Qi hazard, or difficult ground.
- **Vision** (Y): click a square to see exactly what a fighter standing there could see.
- **Background:**
  - **Upload image** (PNG/JPEG/WebP up to 12 MB) sets the picture under the grid.
  - **Opacity** sets how strongly it shows.
  - **Detail** softens and darkens it so tokens stand out.
  - **Grid lines** and **Grid colour** style the squares on top.
- **Undo / Redo:** Ctrl+Z / Ctrl+Y. **Save:** Ctrl+S.

How walls become rules: the rules work on squares. A filled shape makes a square a wall when it
covers the square's centre. A line or outline makes every square it passes through a wall. With
**Show the squares the rules treat as walls** ticked, those squares are tinted. A fight keeps
the version of the map it started with.

## Keys

| Key | Action |
|---|---|
| F | Full screen |
| Tab | Hide or show the side panels |
| Space | End turn |
| S | Step one AI decision |
| Esc | Cancel targeting |
| + / − | Zoom |

## Known limits (2026-09-25)

- One square per token. Large creatures (2×2 and up) are not drawn larger yet.
- Reactions are automatic: features such as Stamina Guard, Guard-Cutting Parry and Qi Armor fire
  on their own when triggered. The table does not ask you first.
- "Sight only" walls block line of sight for targeting and fog. They do not add cover.
- MapTool (rptools.net) inspired the ideas: the vision-blocking layer, token vision and macro
  buttons. **No MapTool code is used.** MapTool is Java under the AGPL v3; copying its code would
  put the whole Factory under the AGPL, and a Java Swing app cannot run in the browser anyway.
