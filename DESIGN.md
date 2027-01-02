---
name: Evra
description: Local-first meeting notes for Windows, laid out as a reporter's steno pad.
colors:
  pad: "#e7efdb"
  band: "#d6e4c6"
  band-deep: "#c2d8ae"
  chip: "#cddcbd"
  chip-edge: "#b4c7a1"
  chip-well: "#dde8d1"
  chip-ink: "#45563f"
  ink: "#16231a"
  muted: "#536052"
  rule: "#2e6b4b"
  rule-ink: "#24563c"
  you: "#1d5a3a"
  them: "#56611a"
  rec: "#e0352b"
  rec-fill: "#b42a21"
  on-rec: "#fff7f2"
typography:
  display:
    fontFamily: "Sofia Sans Extra Condensed Variable, Arial Narrow, sans-serif"
    fontSize: "clamp(2.25rem, 4.6vw, 3.75rem)"
    fontWeight: 800
    lineHeight: 0.95
  timer:
    fontFamily: "Sofia Sans Extra Condensed Variable, Arial Narrow, sans-serif"
    fontSize: "28px"
    fontWeight: 700
    lineHeight: "32px"
    fontFeature: "tnum"
  caps-head:
    fontFamily: "Sofia Sans Extra Condensed Variable, Arial Narrow, sans-serif"
    fontSize: "15px"
    fontWeight: 700
    lineHeight: "18px"
    letterSpacing: "0.05em"
  caps-speaker:
    fontFamily: "Sofia Sans Extra Condensed Variable, Arial Narrow, sans-serif"
    fontSize: "14px"
    fontWeight: 700
    letterSpacing: "0.05em"
  caps-label:
    fontFamily: "Sofia Sans Extra Condensed Variable, Arial Narrow, sans-serif"
    fontSize: "13px"
    fontWeight: 700
    lineHeight: "16px"
    letterSpacing: "0.05em"
  time-tab:
    fontFamily: "Sofia Sans Extra Condensed Variable, Arial Narrow, sans-serif"
    fontSize: "14px"
    fontWeight: 700
    lineHeight: "18px"
    letterSpacing: "0.03em"
    fontFeature: "tnum"
  body:
    fontFamily: "Libre Franklin Variable, Segoe UI, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: "23px"
  body-strong:
    fontFamily: "Libre Franklin Variable, Segoe UI, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 600
    lineHeight: "23px"
  meta:
    fontFamily: "Libre Franklin Variable, Segoe UI, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 500
    lineHeight: "18px"
    fontFeature: "tnum"
  code:
    fontFamily: "ui-monospace, Cascadia Mono, Consolas, monospace"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: "20px"
rounded:
  tab: "4px"
  stamp: "7px"
  control: "8px"
  well: "10px"
  block: "11px"
spacing:
  rail-w: "264px"
  rail-w-narrow: "232px"
  rail-inset: "18px"
  gutter: "44px"
  gutter-narrow: "24px"
  tab-gap: "28px"
  pad-top: "30px"
components:
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.pad}"
    typography: "{typography.body-strong}"
    rounded: "{rounded.control}"
    padding: "8px 16px"
  record-button:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.pad}"
    typography: "{typography.body-strong}"
    rounded: "{rounded.block}"
    padding: "0 16px"
    height: "48px"
  record-button-writing:
    backgroundColor: "{colors.rule}"
    textColor: "{colors.pad}"
  recording-block:
    backgroundColor: "{colors.rec-fill}"
    textColor: "{colors.on-rec}"
    rounded: "{rounded.block}"
    padding: "12px"
  stop-button:
    backgroundColor: "{colors.on-rec}"
    textColor: "{colors.rec-fill}"
    typography: "{typography.body-strong}"
    rounded: "{rounded.control}"
    padding: "0 16px"
    height: "36px"
  copy-button:
    backgroundColor: "{colors.band}"
    textColor: "{colors.ink}"
    typography: "{typography.meta}"
    rounded: "{rounded.control}"
    padding: "6px 12px"
  copy-button-hover:
    backgroundColor: "{colors.band-deep}"
  search-well:
    backgroundColor: "{colors.chip-well}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.well}"
    height: "40px"
  meeting-item:
    textColor: "{colors.ink}"
    typography: "{typography.body-strong}"
    padding: "9px 18px 9px 6px"
  meeting-item-hover:
    backgroundColor: "{colors.chip-well}"
  meeting-item-selected:
    backgroundColor: "{colors.pad}"
  tab:
    textColor: "{colors.muted}"
    typography: "{typography.body-strong}"
    height: "42px"
  tab-selected:
    textColor: "{colors.ink}"
  time-tab:
    backgroundColor: "{colors.pad}"
    textColor: "{colors.rule}"
    typography: "{typography.time-tab}"
    rounded: "{rounded.tab}"
    padding: "2px 7px"
  time-tab-hover:
    backgroundColor: "{colors.rule}"
    textColor: "{colors.pad}"
  point-row-hover:
    backgroundColor: "{colors.band}"
    rounded: "{rounded.control}"
  done-box:
    textColor: "{colors.pad}"
    rounded: "{rounded.tab}"
    height: "16px"
  done-box-ticked:
    backgroundColor: "{colors.rule}"
    textColor: "{colors.pad}"
  notes-quote-label:
    textColor: "{colors.you}"
    typography: "{typography.caps-speaker}"
  notepad-line:
    textColor: "{colors.ink}"
    typography: "{typography.body}"
  notepad-row-typing:
    backgroundColor: "{colors.band}"
    rounded: "{rounded.control}"
  note-writing-row:
    backgroundColor: "{colors.band}"
    rounded: "{rounded.control}"
  note-failed-row:
    backgroundColor: "{colors.band-deep}"
    rounded: "{rounded.control}"
  ask-question:
    textColor: "{colors.ink}"
    typography: "{typography.body-strong}"
  ask-state-row:
    backgroundColor: "{colors.band}"
    rounded: "{rounded.control}"
  ask-failed-row:
    backgroundColor: "{colors.band-deep}"
    rounded: "{rounded.control}"
  ask-suggestion:
    backgroundColor: "{colors.band}"
    textColor: "{colors.ink}"
    typography: "{typography.meta}"
    rounded: "{rounded.control}"
    padding: "6px 12px"
  ask-suggestion-hover:
    backgroundColor: "{colors.band-deep}"
  ask-input:
    backgroundColor: "{colors.band}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.well}"
    height: "40px"
  banner:
    backgroundColor: "{colors.band-deep}"
    textColor: "{colors.ink}"
    rounded: "{rounded.well}"
    padding: "12px 16px"
  stamp:
    textColor: "{colors.rule}"
    rounded: "{rounded.stamp}"
    padding: "9px 13px 8px"
  settings-row:
    textColor: "{colors.rule}"
    typography: "{typography.caps-head}"
  theme-option-chosen:
    backgroundColor: "{colors.band-deep}"
    rounded: "14px"
  rail-settings-current:
    backgroundColor: "{colors.chip-well}"
    textColor: "{colors.ink}"
    rounded: "{rounded.well}"
  assistant-question:
    backgroundColor: "{colors.band}"
    textColor: "{colors.ink}"
    typography: "{typography.body-strong}"
    rounded: "{rounded.control}"
  assistant-switch:
    backgroundColor: "{colors.band}"
    rounded: "{rounded.well}"
    padding: "4px"
    height: "40px"
  assistant-switch-chosen:
    backgroundColor: "{colors.band-deep}"
    textColor: "{colors.ink}"
    typography: "{typography.meta}"
    rounded: "{rounded.control}"
    padding: "0 10px"
  quiet-button:
    textColor: "{colors.muted}"
    typography: "{typography.meta}"
    rounded: "{rounded.control}"
    padding: "0 6px"
    height: "32px"
  quiet-button-hover:
    backgroundColor: "{colors.band}"
    textColor: "{colors.ink}"
  jump-to-latest:
    backgroundColor: "{colors.pad}"
    textColor: "{colors.rule}"
    typography: "{typography.meta}"
    rounded: "{rounded.tab}"
    padding: "2px 8px 2px 6px"
  jump-to-latest-hover:
    backgroundColor: "{colors.rule}"
    textColor: "{colors.pad}"
  chat-item:
    textColor: "{colors.ink}"
    typography: "{typography.body-strong}"
    rounded: "{rounded.control}"
    padding: "7px 12px"
  chat-item-hover:
    backgroundColor: "{colors.band}"
  chat-item-current:
    backgroundColor: "{colors.band-deep}"
  context-meter:
    backgroundColor: "{colors.band-deep}"
    width: "64px"
    height: "4px"
  context-meter-fill:
    backgroundColor: "{colors.rule}"
  code-block:
    backgroundColor: "{colors.band}"
    textColor: "{colors.ink}"
    typography: "{typography.code}"
    rounded: "{rounded.well}"
    padding: "10px 12px"
  go-button:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.pad}"
    rounded: "{rounded.block}"
    height: "48px"
  setup-journey-current:
    backgroundColor: "{colors.chip-well}"
    textColor: "{colors.ink}"
    rounded: "{rounded.well}"
    height: "40px"
  setup-option:
    rounded: "{rounded.block}"
    padding: "14px 12px 15px"
  setup-option-hover:
    backgroundColor: "{colors.band}"
  setup-option-chosen:
    backgroundColor: "{colors.band-deep}"
  setup-tick-box:
    textColor: "{colors.pad}"
    rounded: "{rounded.tab}"
    height: "20px"
  setup-gauge:
    backgroundColor: "{colors.band-deep}"
    height: "6px"
  setup-gauge-fill:
    backgroundColor: "{colors.rule}"
  stamp-line:
    textColor: "{colors.rule}"
    rounded: "{rounded.stamp}"
    padding: "4px 9px 3px"
---

# Design System: Evra

## Overview

**Creative North Star: "The Steno Pad"**

Evra's main window is a reporter's steno pad. A pale green pad holds the open meeting; a deeper green rail owns the left edge with the record control, the meetings by day and the microphone; one deep green rule runs down the middle of the note and the transcript, with the point on one side and the words it came from on the other. Green-black ink carries the text. Everything is one green in different shades; only recording has a colour of its own. Checking a note takes a glance, because every point and its quote share a row across that rule.

The system is flat and quiet. Colour is laid down as whole areas: a darker green band fills a row when it is hovered, focused, being written or has failed; the selected meeting takes the pad's own colour and merges into it; recording turns the record block red. Type is two faces doing two jobs: condensed capitals for titles, section heads, speakers and labels, and one plain sans for everything that is read. Motion is short and purposeful: what just arrived lands emphasised and settles, a button gives a pixel when pressed, and a meeting comes in once from just below.

The world runs in light and dark. Light is the default; Dark, or Match Windows (which follows Windows' app mode), is chosen in Settings. At night the pad goes almost black-green, the rail a step lighter, the rule and ink brighten; the roles and structure do not change.

**Key Characteristics:**
- A deeper green rail (264px) beside a pale green pad, no other panels; the one list that opens over the pad (the Assistant's Chats, on a narrow window) lies flat on the pad's own ground.
- One hue: every surface, ink and speaker is a shade of the same green; red is the only other colour.
- One timed centre rule (2px, rule green) drawn row by row, with square detents at section heads and speaker changes.
- State shown as filled areas in band greens, never as outlines.
- Red only while recording.
- Condensed uppercase display face for structure; Libre Franklin at 15px for reading and 13px for metadata.
- Provenance as a rotated rubber-stamp mark: Evra's own word on what it did, or suggests, on this PC.

## Colors

A one-green palette: the pad and its bands, a deeper rail, a deep green rule, green-black ink and two speaker greens, all shades of one hue, plus one red kept for recording. Every token has a dark-mode value (in the sidecar) under the same name.

### Primary
- **Steno Rule Green** (rule): the structural colour. Draws the centre rule, the detents, the time tabs, the stamp, the focus ring, the caret, the thin scrollbar and the record button while a note is being written. Section heads on the note sheet are set in it.
- **Deep Rule Green** (rule-ink): the same green a step darker, for the caps titles of the writing, reading and failed rows where they sit on a band fill.

### Secondary
- **Recording Red** (rec): the dot on the Record button and the live pip beside a meeting in the rail.
- **Recording Fill** (rec-fill): the whole record block while a call is being recorded, with the Stop button's text.
- **Warm White** (on-rec): text, level meters and the Stop button on the red block.

### Tertiary
- **Deep Speaker Green** (you): the owner's speaker name in quotes and the transcript, and "From your notes" before a quote of the owner's own line.
- **Olive Speaker Green** (them): the other side's speaker name.

### Neutral
- **Steno Pad** (pad): the main surface, the selected meeting in the rail, the background of time tabs and transcript times so they sit on the rule.
- **Pad Band** (band): row fill for hover and focus on note points, the highlighted transcript line, the writing row, the Copy button, the title being edited, the "with" name being edited, the line being typed in My notes; on the Ask tab the input, the one-click questions and the reading, not-discussed and unchecked rows; on the Assistant page each question, an answer while it is written, an answer that ended without one, the field and the switch, the starters, chips and choices, code, and a chat under the pointer in the Chats list.
- **Deep Band** (band-deep): stronger fill for the failed-note row, a failed question and a failed answer, notices (banners) and the question before removing a name from all meetings, text selection, Copy and one-click hover, the chosen side of the Assistant's switch, the open chat in the Chats list, and the first frame of a landing line.
- **Rail Green** (chip): the rail, a deeper shade of the pad.
- **Rail Edge** (chip-edge): the 1px line where the rail meets the pad and above the microphone, and down the left side of the Chats panel.
- **Rail Well** (chip-well): wells cut into the rail (search, microphone) and meeting hover.
- **Rail Ink** (chip-ink): secondary text on the rail (claim, day heads, times, placeholder, icons).
- **Green-Black Ink** (ink): all primary text, the heavy rule under the tabs, primary buttons.
- **Muted Green-Grey** (muted): metadata, unselected tabs, quotes at rest, transcript times.

### Named Rules
**The One Green Rule.** Every surface, text and speaker colour is a shade of the one green. A new colour needs a job no shade can do; so far only recording has one.

**The Red Is Recording Rule.** Red appears only for recording: the Record dot, the red record block with its meters, and the live pip in the rail. Errors and failures are not red; they fill with Deep Band.

**The Colour As Area Rule.** A state fills the whole row or block it applies to (band on hover, focus and writing; band-deep on failure and notices; pad for the selected meeting). It is never a thin coloured border.

## Typography

**Display Font:** Sofia Sans Extra Condensed Variable (with Arial Narrow, sans-serif)
**Body Font:** Libre Franklin Variable (with Segoe UI, system-ui, sans-serif)

**Character:** Tall condensed capitals stamp the structure of the pad like printed headings on a form; a sturdy, plain sans carries everything a person reads. Both faces are bundled with the app, Latin only, and never fetched.

### Hierarchy
- **Display** (800, clamp(2.25rem, 4.6vw, 3.75rem), 0.95): the meeting title, a page's title (Open promises, Settings, a chat's title) and the welcome title; balanced, at most two lines, max 18ch on the welcome.
- **Wordmark** (drawn, 35px tall): the app name at the top of the rail, and of first-run setup's rail, is not set in either face but drawn in the app icon's brush lettering (see Components, Wordmark).
- **Typed name** (800, 30px, 1): the owner's name as they type it on the welcome card, the type the rail's name was set in before it was drawn.
- **Cover name** (drawn, 72px to 100px tall with the window): the app's name on the welcome card's cover, the rail's Wordmark drawn large, and nowhere else.
- **Timer** (700, 28px, 32px, tabular): the elapsed time on the red record block, and the share downloaded on first-run setup.
- **Setup name** (700, 28px/30px, 0.05em, uppercase): a setup's name on first-run setup (Best, Light, Transcripts only), the timer's size in the caps face, so a choice reads at a glance from across its row.
- **Caps head** (700, 15px/18px, 0.05em, uppercase): note section heads (rule green), the stamp's first line, the writing and failed row titles, the Chats list's head.
- **Caps speaker** (700, 14px, 0.05em, uppercase): speaker names in quotes and at each transcript turn, "From your notes" before the owner's own line, the "where it came from" column head, "Listening…", day heads in the rail and in the Chats list.
- **Caps label** (700, 13px/16px, 0.05em, uppercase): small rail labels (Microphone, Recording), and in muted ink the groups within the Assistant's list answers (You promised, They promised).
- **Time tab** (700, 14px/18px, 0.03em, tabular): the clickable times on the note's centre rule.
- **Body** (400, 15px/23px): note points, quotes, transcript lines, notices, the Assistant's answers; body-strong (600) for tabs, buttons, meeting names, questions and chat titles.
- **Meta** (500 or 400, 13px/18px to 20px, tabular): the date line, meeting times and durations, the line count, the stamp's model and count, the Copy button, the transcript times, the keyboard hint, the Assistant's count, coverage, stage and label lines.
- **Code** (400, 13px/20px, the system monospace: ui-monospace, Cascadia Mono, Consolas): code in the Assistant's General answers, inline and in blocks, and nowhere else. It is the one text not set in the two faces; Windows has it, so nothing is bundled or fetched.

### Named Rules
**The Two Sizes Rule.** Libre Franklin runs at two sizes only: 15px for anything read and 13px for metadata. Hierarchy comes from the condensed caps and from weight, not from more text sizes.

**The Caps Are Structure Rule.** The condensed face is always uppercase, bold and tracked (0.05em), and is used for names of things: titles, heads, speakers, labels. It never sets a sentence.

## Layout

A two-column window: the green rail at a fixed width (264px, 232px below 860px wide) and the pad filling the rest. The rail stacks wordmark and claim, the record block, search, the meetings scrolling by day (fading out over the last 28px), and the microphone at the foot; its contents sit 18px in. On short windows (600px tall or less) the rail tightens: smaller top padding, a 44px record button, and the claim and microphone label become screen-reader only.

A meeting's row in the rail: its title, then its time and length, who a 1:1 was with ("with Priya"), and "No note" when it has none and none is being written. A dot instead marks one being recorded or written.

The pad has a gutter of 44px (24px below 860px wide) and starts 30px down: title and date line on the left, the stamp at the top right, then the tab bar at a fixed 42px minimum height with 28px between tabs and Copy as Markdown pushed to its end, so the heavy rule never moves between states. The head is a size container, so nothing is cut in the smallest windows: on a strip narrower than 35rem the tabs close up to 20px, and below 33rem Copy folds to its icon, its words kept as its name and read out.

The note sheet is a container-queried grid. At 600px of sheet or wider each row is point | rule cell (5.75rem) | quotes (0.9fr), with a column head over the quotes. Narrower, the rule cell (4.75rem) moves to the left and the quotes fold beneath the point. The transcript uses the same 4.75rem rule cell on the left with the time sitting on the rule, then a 4rem speaker column, then the words, so every wrapped line keeps one left edge. Extra space for a speaker turn is padded inside the cells so the rule runs through unbroken.

On a wide window a meeting's content stops at 66rem (the measure) and stays left-aligned on the pad, so a row never stretches too far to read across.

The Assistant page is a size container on the pad: its head, then its thread on the sheet, then its box, within the measure. From 68rem of page (a window about 1,350px wide) its Chats list takes a 15rem column at the right, which still leaves the sheet its three columns with a point cell of about 300px; on a narrower page the list is a panel, so the default window keeps the whole sheet for the thread.

### Named Rules
**The One Rule Rule.** The centre rule is drawn by every row's middle cell (a 2px rule-green line), so it is continuous across sections and turns. Square 10px detents mark section heads on the note and speaker changes in the transcript.

## Elevation & Depth

Flat. There are no drop shadows anywhere. Depth comes from tonal areas: the green rail against the pad, wells cut a step lighter into the rail, band greens over the pad. Lines are drawn, never shadowed into depth. The 2px ink rule under the tabs and the 5px ink bar under the selected tab are painted backgrounds (a gradient sized to the bottom edge), because at 150% display scaling an inset shadow leaves a hairline down a tab's side. The 1px rail edge on the rail, above the microphone and down the left side of the Chats panel is an inset box-shadow; those edges sit on whole pixels. One card sits over the app, the welcome on first run, and it has no shadow either: the scrim dims the app around it and a 1px rail-edge line draws its edge.

### Named Rules
**The Flat Pad Rule.** Nothing floats, but for one sanctioned exception: the welcome card over the dimmed app on first run. If something needs to stand out, it gets an area of colour or a line, not a shadow, and so does the welcome card.

## Shapes

Gently rounded, never pill-shaped except for dots and meters (the level meters and the Assistant's context meter). Small marks (time tabs, Jump to latest, keyboard hint) and inline code take 4px; the stamp 7px; buttons, sheet rows, the Assistant's chats and the sides of its switch 8px; wells (the switch, the field, code blocks) and banners 10px; the record block, rail meeting items and the setups to choose from on first-run setup 11px (a skeleton standing in for them too). A selected meeting is rounded on its left side only, so it opens into the pad. Recording and live indicators are full circles (8px and 12px). Stamps are the one rotated shape (-1.2deg), laid flat and wrapping when the window is narrow.

## Components

### Buttons
- **Shape:** gently curved (8px); the record button and record block 11px.
- **Primary:** green-black ink fill with pad-coloured text, semibold, 8px 16px (Write note, Retry, banner action, Ask, Ask again); hover lightens the ink to 88%.
- **Primary, disabled:** ink at 40% with the same pad-coloured text and no hover (Ask and Ask again while an answer is being written or the meeting is recording).
- **Go:** the record button's shape for a page's one decisive action: 48px tall (44px on short windows), 11px radius, ink fill, pad-coloured semibold words, 20px left and 16px right, then a 16px arrow that moves 3px right on hover (Set up {name} and Open Evra on first-run setup). Disabled, ink at 40%.
- **Record:** full rail width, 48px tall (44px on short windows), ink fill, a 12px red dot then the word. While busy it is disabled and shows the stage; while a note is being written it fills rule green.
- **Recording block:** the record button becomes a red-filled block (rec-fill) with a "Recording" caps label, the running timer, a warm-white Stop button (36px) and two level meters (you, them).
- **Copy as Markdown:** band fill, 13px semibold with a 16px icon, 6px 12px; hover fills band-deep; the label changes to Copied or the failure text for 2 seconds, and the icon with it (a check, or an alert circle). Folded on a narrow strip, it is the icon alone, 40 by 32px, as tall as unfolded.
- **Icon button:** 32px square, muted icon, fills band on hover (rename, closing the Chats panel).
- **Quiet button:** 13px semibold muted words after an optional 16px icon, 32px tall, 6px each side, 8px radius, no fill; hover fills band with ink words (Copy, Regenerate, Shorter and More detail under a General answer). A row of them starts at its text's edge.

### Inputs / Fields
- **Style:** wells in the rail: rail-well fill, no border, 10px radius, 40px tall, ink text, rail-ink placeholder and icons. Search shows a Ctrl K keyboard hint (1px outline, 4px radius) that hides below 860px.
- **Title edit:** the title becomes an input in the same display type on a band fill. Enter saves and Escape cancels, either putting the focus back on the pencil; a held Enter saves once. An empty title, or one that couldn't be saved, is refused in a 13px muted line under the input, which stays open.
- **Who it was with:** the date line ends "1:1 with" and the person's name, or "1:1 · Add who it was with", as a link-style button (semibold ink with a rule-green underline, like Check again). It opens an input in the same 13px type on a band fill, suggesting everyone named so far; Enter saves (an empty name says no one), Escape cancels, and either puts the focus back on the button. A refused name shows a 13px muted line under it and the input stays open: "You" is the owner's, and any other refusal, or a save that fails, says the name couldn't be saved. With a name linked, two quiet 13px buttons sit under the open input (muted, underlined in rule green on hover, as Not a promise): "Rename {name} everywhere" and "Remove {name} from all meetings". Rename puts the input in rename mode, starting from the name: Enter renames them in every meeting; a name someone else has, "You" or an empty name is refused in the same muted line, as is a save that fails, and the input stays open; Escape goes back to the "with" input. Remove asks first, in place: a band-deep block (10px radius, 12px 16px) with "Remove {name} from all meetings? They will show as Them again." in body-strong, then Remove (primary) and Keep (pad fill, band on hover), which takes the focus as the safe choice; Keep and Escape put the focus back on the quiet button. Removed, the line reads "1:1 · Add who it was with"; a removal that fails says "Evra couldn't remove them. Try again." under the buttons.
- **A recording cut short:** under the date line, in muted meta, "This recording stopped at 14:03, when Evra closed. Its transcript up to then is kept." A recording Evra closing cut short (a crash, a forced close) ends at its last line; the Note tab offers Write note as for any meeting without one.
- **Focus:** a 2px rule-green outline offset 2px, everywhere, drawn at once: every element holds the ring's colour at rest, so no colour transition fades it in.

### Navigation
- **Meetings in the rail:** grouped under caps day heads; each item is the title (semibold) over a 13px meta line (time and duration). Hover fills rail-well; the selected item takes the pad colour and merges into the pad. A live meeting shows a red pip and "Recording"; a meeting whose note is being written shows a rule-green pip.
- **Tabs:** Note, Transcript (with a line count), Ask and My notes on a 2px ink rule; unselected muted (ink on hover), selected ink with a 5px ink bar that draws out from its middle over 220ms. Arrow keys cycle the tabs; only the selected tab is in the Tab order. A meeting being recorded opens on My notes, any other on its Note; when a note starts being written the Note tab comes forward. Copy as Markdown belongs to the Note tab only.
- **Settings in the rail:** at the foot, below the microphone, as Windows apps place it: the sliders icon, the word and a Ctrl , hint, in rail ink. Hover fills rail-well; while Settings is open it keeps that fill with ink text.
- **Promises in the rail:** under the record block, above the meetings, drawn as Settings is: the check-list icon, the word and how many are still open (13px, tabular, read out as "3 open"; no number at none). The open page keeps the rail-well fill with ink text.
- **Assistant in the rail:** right under Promises, drawn the same way: the speech-bubble icon, the word and a Ctrl J hint as Settings shows Ctrl , (hidden below 860px wide and on short windows), with no count. Ctrl+J opens it from anywhere. The open page keeps the rail-well fill with ink text.

### The Note Sheet (signature)
Each note point sits on a row with its time tabs on the centre rule and its quotes on the far side, each quote led by a coloured caps speaker name, clamped to four lines. A point taken from the owner's notes also quotes the typed line it rests on, after the transcript lines, led by "From your notes" in the owner's deep green caps. Hovering or focusing a row fills it band green, brings the quotes from muted to ink, and keeps the time tabs on the band. A time tab is a small rule-green outlined tab on the pad; hover and keyboard focus both fill it rule green with pad text (no second ring). Pressing one opens the transcript at that line, filled the same band, with the focus on the Transcript tab, as opening a meeting from a promise does.

An action item's point starts with a Done box on its first line, drawn like a time tab: 16px, a 1.5px rule-green line at 60%, 4px radius (full rule green on hover). Ticked, it fills rule green with a pad-coloured tick, and the point is struck through in muted ink. Keyboard focus draws the 2px rule-green ring around the box. Decisions and open questions have no box.

### Note States
The writing and failed states are drawn as rows on the sheet. Writing: a band row with a caps title in deep rule green, a sentence, and a short stretch of rule running down a faint one in the rule cell. Failed: a band-deep row with the reason and a Retry button. A note written with something left out (a list that couldn't be made, or a part of a long call that couldn't be read) opens with a band row, "Part of this note is missing", one sentence per gap, and Try again, which writes the note again; the rest of the note shows under it.

### Transcript
Lines sit on the same rule with their time on it in 13px meta type; the speaker is named once per turn, in coloured caps in its own column, and an 8px detent sits on the rule in the space between turns. Once the owner says who a 1:1 was with, the other side is named instead of "Them" (and so are their quotes on the note); a name too long for the column wraps inside it. Hover fills a line with half a band. While live, a row below the last line says "Listening…" beside a pulsing rule-green dot, where the rule fades out; it shows before the first line too. A newly arrived line lands at heavier weight (640) and settles to 400 over 900ms; a cited line fills band-deep and settles to band over 1400ms.

### Ask
The meeting's questions as a thread on the note sheet, with a form fixed under it. Each question heads its rows in body-strong (15px, 600) with a square detent on the rule; its answer is note rows (point | time tabs on the rule | quotes), and when only the parts of a long call that match the question were read, a 13px muted line under the points says so. While the answer is being written, a band row shows a caps title in deep rule green over the progress rule; "Not discussed in this meeting." and an answer that couldn't be checked are band rows; a failure is a band-deep row with its reason and, where asking again can help (not for a question too long for the model's settings or a meeting with no transcript), an Ask again primary button. The thread fades out over its last 28px above the form. The form: one-click questions as band-filled buttons (like Copy as Markdown), then the input, a band well (10px radius, 40px tall) with an Ask primary button; Enter asks. Everything that asks is disabled (band at half strength, muted text) while an answer is pending or the meeting is recording, when the empty thread says so instead of its intro; a refusal is a 13px muted line under the input. The newest question scrolls into view when asked and again when its answer lands, stopping clear of the fade, and the input takes focus back. On short windows the form tightens and, once there are questions, the one-click questions step aside.

### My notes
The owner's notepad, on the note's sheet: one row per typed line. The line is an auto-growing field in the point cell, in body type with no box, so it reads as writing on the pad. The time it was first typed sits on the rule as a time tab once it has one, and pressing it opens the transcript on the line being said then; a line typed before or after the call has no tab. Once the note is written, the quotes cell shows the transcript lines the line was linked to, as on the note sheet. The field being typed in has the 2px rule-green focus ring, as every text field does (4px radius), and the caret is rule green; its row fills band from edge to edge, its quotes come up to ink and its time tab stays on the band. Hover fills nothing, so the pointer resting on a line never reads as the line being typed in. An empty pad is one line, focused, with the placeholder in muted ink; only arrowing along the tabs leaves the focus on the tab strip. Enter starts the next line, Backspace on an empty line goes back to the end of the one before, and Up and Down step between lines from a line's first or last row; a click below the lines carries on from the last one. While recording, the pad fades out over its last 28px above a strip on the same rule: the last two transcript lines on the far side (caps speaker, words in muted ink, two lines each and one on short windows) with their times on the rule in 13px meta type, then "Listening…" beside the pulsing dot where the rule fades out. A save that fails shows a banner above the tabs, so it is seen whichever tab is open; the lines stay on the pad.

### Promises
Every open promise across the 1:1s, on a page on the pad with its own scroller: the display title "Open promises", then the note's sheet with two sections on the rule, "You promised" and "They promised" (caps heads in rule green, a detent each), newest meeting first. Each row is a note row. The point cell has the Done box and the task, and under it a 13px muted line: the due date, then a quiet "Not a promise" (muted, underlined on hover). On the rule is the time tab of the line it came from; it opens that meeting's transcript at the line, filled band and in view, with the Transcript tab focused. On the far side, "{name or Them} · {meeting} · {day}" is a 13px link, muted with a faint rule-green underline and ink while the row is hovered or focused; it opens the meeting on its note. Ticked, the box fills rule green, the task is struck through in muted ink, and the line reads "Done" in deep rule green with an Undo link for 5 seconds; then the row leaves. "Not a promise" sets the promise aside the same way: the task goes muted but is not struck through (it wasn't done), and the line reads "Set aside" (semibold) with Undo, which takes the focus; the Done box still works. Until a row leaves, a refreshed list keeps it in its place, and Undo brings it back there, open again (a promise set aside shows on its meeting's note again too). A row that leaves with the keyboard focus in it hands the focus to the Done box now in its place, else the one before it, else the page's title. Under the lists, the **Set aside** section holds what was set aside, the most recently set aside first: its caps head in rule green with a detent, and beside it a 13px muted "Show {n}" (underlined on hover), "Hide" once open; it is folded each time the page opens, and left out with nothing set aside. Each row is a note row with a box-wide gap where the Done box would be: the task in muted ink, not struck through, and under it a 13px muted line, its due date, then "You promised" or "They promised" and Put back, drawn as Undo is; its time tab is on the rule and its meeting on the far side, as on the lists. Put back returns the promise to its place in its list (and its note), and hands the focus to the next row's Put back, else the one before, else Show/Hide, else the title; a double-click or a held Enter puts back that one row only. A row set aside from a list joins the section once its 5 seconds are over. The Assistant's list answers show the same rows, through the same sections (not Set aside), so a tick, its Undo and the rail count behave the same on both. A task said in a chat is a row like the others: no time tab, its chat and the day as the far side's link, which opens that chat (plain muted text once the chat is gone), and "Reminder Tomorrow 09:00" on its muted line while one is to come. A clicked reminder opens this page, and its tasks offer "Remind me again in an hour · tomorrow" on a 13px line of their own. With nothing open, one muted sentence says where promises come from. Every page that shows promises (this one, and the Assistant for its list answers) reads them again as it opens; when they couldn't be read and nothing is shown yet, one muted sentence says so and to open the page again.

### Assistant
Asking about the meetings, or anything, in chats that are kept, on a page on the pad that comes in as a meeting does: the head, then the thread on the note sheet, then the box fixed at its foot, all within the measure, with the Chats list beside them or over them. The page is a size container: from 68rem of page (a window about 1,350px wide) the list is a column at its right; narrower, it is a panel (see Layout).

**The head.** The chat's title in the display type, two lines at most, renamed in place as a meeting's title is: the pencil opens an input in the display type on the band; Enter saves and Escape cancels, either putting the focus back on the pencil; an empty title asks for one, and a save that fails says so in a 13px muted line with the input kept open. A chat with no question yet is titled "New chat", with no pencil and no line under it. Under the title, in 13px muted tabular type: when the chat was last used ("Today 16:40", "Yesterday 10:05", "Wed 25 Nov 12:15"), "Not saved" for a chat kept in memory only, then a quiet "Delete chat" (underlined in rule green on hover, as Not a promise). Delete holds the chat five seconds, as a tick does: the line reads "Deleted" (semibold) and Undo (link-style), the title goes muted and the box steps aside; then the page opens a new chat. When the chat's summary nears its room, a line under the head carries the meter: a 64 by 4px bar (full radius, band-deep, filled rule green to the summary's share, level with the sentence's first line), then "This chat is long, so Evra keeps a summary of its start." in 13px muted and "Start a new chat with a summary" as a link-style button in the same sentence, which opens the continued chat. While the list is a panel, New chat and Chats sit at the head's top right as band-filled buttons drawn as Copy as Markdown is (13px semibold, a 16px plus or speech-bubble icon, band-deep on hover, and on Chats while its panel is open); on a head narrower than 36rem they fold to their icons, 40 by 32px, their words kept as their names.

**The thread.** On the note sheet, scrolling between the head and the box, it fades in over its first 12px and out over its last 28px; exchanges sit 18px apart.
- **A question** is a band row across the whole sheet (8px radius): the question in body-strong, wrapping anywhere, 11px above and below it, with a square detent on the rule beside its first line.
- **While its answer is prepared**, the question's band reaches down to hold it, as one block (square corners where they join): a 13px muted stage line ("Planning", "Reading 3 notes", "Reading notes" for a catch-up, "Checking 4 points", "Folding earlier turns"; "Loading the model…" while the model loads, a line that passes and is never kept as a step) beside the progress rule in the rule cell, as the note's writing row draws it. A General answer streams inside the same block: its label line, then the text as it arrives, the progress rule beside it. Stop (or Esc) shows the answer as stopped at once, with whatever it had written.
- **An answer with rows, points or text** settles onto the pad (the band leaves it with the row's 140ms fill change) and only its question keeps the band. It is led, 12px under the question, by a 13px muted line: a list's count line ("4 open promises from 3 meetings, 16–22 Nov", "No open promises, 16–22 Nov"), a topic, detail or catch-up's coverage line ("Searched 9 meetings · 1–30 Nov · read 3 notes", "all dates" when it has none), or "General · not from your meetings or the web". After it, 12px on (or at the start of the next line when it wraps), a quiet "Steps" toggle with a 12px chevron (13px muted, underlined in rule green on hover), folded each time the chat opens; open, the record shows on a 13px muted line under it, "Planning · Reading 3 notes · Checking 4 points". It shows when the record holds a step other than Writing; loading never enters it.
- **Tasks** a turn saved stand under its answer, a point each: "Added to Promises" ("Changed in Promises", "Set aside", "Done") in 13px semibold deep rule green, then the task; under it a 13px muted line, "Due by Friday · Reminder Tomorrow 09:00", with Change and Undo drawn as Undo is on Promises. Change opens a 13px input on band, "When should I remind you?", with Set; Escape closes it. A task whose time Evra could not read has the input open from the start. A time it still can't read says so in a muted line under it, and keeps the words. A reminder Evra set is answered in its own words, with no label and no Regenerate.
- **List answers** are the rows themselves. Promises are the Promises page's rows, from the window's one list and through its sections, the groups named in small muted caps ("You promised", "They promised", no detent): the Done box, the task and its due line with Not a promise; the time tab of its line on the rule; who, which meeting and when as the far side's 13px link. A tick, Not a promise and their Undo behave as on the Promises page, and a row that leaves leaves the answer too; with fewer rows shown than counted, a 13px muted line under them says "{n} done or set aside since". Decisions and open questions are note rows: the point; on the rule, the time tab of the line it came from, which opens that meeting's transcript at the line; on the far side, the meeting as the same 13px link (with no name for a meeting that has none). Meetings are rows that are each one button: the title (body-strong), and on the far side its date line in 13px muted; it opens the meeting on its note. An answer of several lists (/week) gives each its own count line.
- **Grounded answers**: a topic or catch-up point is a note row with its meetings on the far side as stacked 13px links (title and day, 4px apart), each opening the meeting on its note; a detail point is a note row as on the note sheet, its time tabs on the rule and its quoted lines on the far side. When the check removed points, a 13px muted line under them says "{n} points removed: not in the notes".
- **General answers**: after the label line, the text in the point cell, rendered by Evra's own Markdown subset in the page's type: paragraphs 8px apart; # to ### as body-strong lines; bold at 600; italic slanted (no italic face is bundled); lists with muted markers and tabular numbers, one level deep, 22px in; quotes indented in muted ink; tables in their own sideways scroller, with caps 13px muted heads and rows parted by 1px band-deep lines; a rule as a 1px band-deep line; code inline on the band (4px radius, 1px 4px) and in blocks as code wells (band, 10px radius, 10px 12px, scrolling sideways) with a quiet Copy at their top right, both in the code face; a link as its words with the address after them in muted ink, never live; an image as its alt text. The far side stays empty, because nothing in a General answer comes from the meetings. Under the text sit quiet buttons, 4px down: Copy (Copied, with a check, for two seconds) and, on the chat's last General answer, Regenerate (a circular arrow), Shorter and More detail, which are disabled while an answer is written in the chat. A General answer that sounds like the meetings has "Ask My meetings instead" as a band button between its text and them.
- **Asking back**: the question in 15px body type on the pad ("Who do you mean?", "Which dates?", "Which meeting?"), with its choices 8px under it as band buttons (people by name, at most six; This week, Last week, This month), or the five newest meetings in scope as meeting rows. A choice runs at once. With nothing to choose, a 13px muted line under the question says "Type the answer in the box below."
- **Chips** follow an answer 12px under it, as band buttons 8px apart: "Only overdue", "Theirs only", "Mine only", "Catch me up on {name}". The thread's band buttons (starters, chips, choices, Ask My meetings instead) are drawn as the Ask tab's one-click questions: band, 13px semibold, 6px 12px, 8px radius, band-deep on hover.
- **An answer that ended without one** stays in its question's band, joined under it as one block: the sentence in 15px body type, any steps under it, and its one action, Ask in General, as a small primary button (ink, 4px 12px) on the far side, folded under the sentence on a narrow sheet. The sentences: "Searched 8 meetings, 1–30 Nov: nothing on this." and "This isn't in your meetings." (both with Ask in General), a decline ("Evra doesn't guess how people felt. Ask what was said, and you'll get their words.", "Evra doesn't build a case about a person from meetings."), an answer none of whose points held ("4 points removed: not in the notes"), "Stopped" or "Stopped: a recording started." before any text, and "An answer that used a deleted meeting was removed" under its kept question. A General answer stopped part-way keeps its text on the pad, with its Stopped line as a band row of its own 8px under it.
- **A failed answer** joins the block in band-deep, with its own 11px above: the caps title "Not answered" in deep rule green, then the reason in the note's words (for Ollama and the model, what to do: "Ollama isn't running. Start it from the system tray (or install it from ollama.com)."; "The note model isn't installed in Ollama. Choose another in Settings, or install it with ollama pull."), Steps in ink at 80% (muted is too faint on band-deep), and Ask again (primary) on the far side, which asks the same question in its mode, wherever asking again can help (not for a question too long for the model's settings).
- **Following**: the thread follows the bottom while it is within 40px of it, and scrolling up stops that; an answer taller than the view lands with its question at the top of the view. Whenever the view is off the bottom, "Jump to latest" sits on the rule at the thread's foot, drawn as a time tab: pad fill, a 1px rule-green line at 60%, 4px radius, 13px semibold rule-green words after a 12px down arrow; hover and focus fill it rule green with pad words. On a narrow sheet it folds to its arrow, its words kept as its name. Opening another chat or page while an answer is written never stops it.

**The box.** Fixed under the thread as the Ask tab's form (12px above, 24px under; 8px and 12px on short windows): the switch, the field, Talk and Send in one row, 8px apart, and on a box narrower than 34rem the switch on its own row above. The switch, "My meetings" and "General", is a radio group in a band well (10px radius, 40px tall, 4px inside, 2px between its sides): each side 13px semibold with 10px each side and 8px radius; the chosen side fills band-deep with ink words after a check, the other is muted (ink on hover); the arrow keys move between them. It belongs to the chat (My meetings for a new one): the next question carries it, and Ask in General moves it. The field is a band well (10px radius, at least 40px tall, 8.5px 12px) that grows with its text to eight lines, then scrolls, with "Ask about your meetings, or anything…" in muted ink; Enter sends the trimmed text, Shift+Enter makes a new line and Esc stops the answer being written; a question holds up to 2,000 characters. Send is a primary button 40px tall; while the open chat's answer is written it becomes Stop, in the same place and look, Enter waits, and everything else that asks in the chat (starters, chips, choices, offers, Regenerate, Shorter and More detail) is disabled (band at half strength, muted words). Under the box, 8px down and 4px apart, come 13px muted lines: "Don't save this chat" on an empty chat, its checkbox drawn as the Done box (ticked, it fills rule green); a refusal, read out as it changes ("You can ask once the recording ends.", "You can ask once the note is written.", "Wait for the answer in "{title}", or stop it.", and with no chat to name "Wait for the answer on the meeting's Ask tab, then ask again."; "Type a question of up to 2,000 characters.", "That chat is gone."); and, only while the open chat's answer is written, "The model is partly on the CPU, so answers will be slow." Typing / at the start of the field opens the commands in place, directly above it, the thread giving up the room: a row each (8px radius, 6px 12px), the command in body-strong and its line in 13px muted 12px after it: /promises "Your open promises, both ways", /week "This week's decisions, promises and open questions", /catchup "Catch me up on someone" and /general "Ask once in General"; the active row fills band; the arrow keys move, Enter picks and Escape closes.

**Talk.** A 40px band button between the field and Send, "Talk", turns the microphone on and lets the owner speak with Evra, hands-free, in the same chat; nothing else ever turns it on. It is disabled while an answer is written, and not there with no AI model set up. "Starting…" shows on it until Python has taken the talk, and while a press waits for the last talk to close (a second press gives that one up); then a strip takes the box's place (12px radius, 14px 16px inside, 12px between its rows; 10px and 8px on short windows).
- **Dark only while it listens.** The strip is a band; while the microphone takes what is said it turns to the ink with pad words, and its muted text, wells and rule follow (74% and 16% of the pad mixed into the ink). At night that makes it pale. It is never red: nothing is recorded.
- **First row**: the mark, twelve 4px bars in a 34px row; the state's word in 28px caps over a 13px muted line; the box's switch at the right, which counts from the next answer. "Searching the web" or "Looking in your meetings" takes the word's place meanwhile. "Listening" / "Microphone on: {name}" (two lines at most, the whole name as a tooltip), "Thinking" / "Microphone still on: keep talking if you weren't done", "Speaking" / "Microphone ignored while Evra speaks", and "Starting" / "Turning the microphone on" and "Ending" / "Turning the microphone off" around them. On a strip narrower than 34rem the switch has a row of its own.
- **The mark** follows the microphone's level while listening, running out from its middle; a swell passes along it while Evra thinks, and all of it moves while Evra speaks. Without motion it stands still, highest in the middle.
- **Under that**, only when there is something to say, 13px: what went wrong in the turn ("Evra didn't catch that. Say it again, or type it.").
- **Last row**: the "Type instead…" field, which goes on with whatever was typed in the box and gives it back, then the buttons, 36px tall: Skip while thinking and Stop speaking while speaking (both primary, with Esc beside the words), then End talk (primary while it is the only one). Esc does the same from anywhere in the window, after a menu, the Chats panel or a title being renamed; while listening it does nothing. End talk reads "Ending…" until the microphone is off; if that doesn't come within some seconds, the strip says again how the talk goes, and End talk can be pressed again.
- **In the thread**, a turn grows in its own row as the owner goes on; typed words show at once. While an answer is said, the words not yet spoken are muted. One cut off keeps what was heard, over a "Cut off" band row; one stopped before any sound is its question with "Skipped" in the same block, with no Copy. What was looked up in My meetings shows the words said, then the points or rows a typed answer has; a question back shows its choices. Nothing else asks in the chat meanwhile: no starters, no Regenerate, Shorter or More detail.
- **The end** is a 13px muted line under the box until the next question: "Talk ended.", or why ("Talk ended: nothing was said for two minutes."), then how long it was and, in a chat that is kept, "Write the note" as a link.
- **The note of a talk.** The line under the title of a saved chat in which the owner spoke also has "Write the note" before Delete chat, and once there is one "Open the note" and "Update the note" in its place. Writing it opens the note's own page in Meetings at once, where its progress shows. Refused, a 13px line over the box says so: "The note can't be written right now. Try again once nothing is being recorded or written." On that page, and in the rail, "Talk" stands where "1:1" or a name would, and no one can be named. A next step with a reminder says when in 13px muted under it ("Reminder Today 15:00") until it is ticked.
- **The end, otherwise:** A talk that can't start says why in the same place, and a microphone that won't open shows the banner a recording shows. With no voice on the PC, the Talk row of Settings stands in the box's place, its line "Evra needs its voice first.", with Not now beside it.
- The focus goes to the strip's field as a talk opens and back to the box as it ends, unless the owner is somewhere else by then. Opening another chat or page ends the talk; minimising does not. The strip goes at once, and until the microphone is off a 13px muted line over the box says "Turning the microphone off", in whichever chat is open.
- **Still talking elsewhere.** The page never goes to another chat by itself. A talk that was left and hasn't ended after some seconds shows its strip over whatever is open, above the chat's box or at the foot of any other page: "Still talking in "{title}"" in 13px semibold over the state's word and what the microphone does, the mark at the left and End talk at the right, in one row at any width. It has no field and no switch, the page's own box and what is typed in it stay, and Talk is off in the box until it ends. Opening the talk's own chat brings the whole strip back. Once shown it stays until the talk is over, whatever the owner opens next. If it had the focus as it goes, the focus moves to the box, or to the page's title on another page. A talk that opens after the page has said it couldn't start is ended at once, as one that was left.

**The empty thread.** Starters sit at its foot, 16px above the box, with no fade: band buttons, each shown only when Evra has what it needs to answer it: "What did I promise this week?", "What's overdue?", "What did we decide last week?", "Catch me up on {name}" and "What's still open from my last 1:1 with {name}?", where {name} is who the newest 1:1 with a note was with. With the switch on General, two plain starters show instead: "Draft a short agenda for a 1:1" and "Explain something in plain words". Without the data, nothing shows but the box.

**The Chats list.** Its head is the caps "Chats" (15px, rule green) with New chat (a band button with a plus icon). Then come the chats by the day they were last used, newest first, under caps day heads (14px, muted), as the rail lists meetings. Each chat is one button (7px 12px, 8px radius): its title (body-strong, one line, cut with an ellipsis) over a 13px muted tabular line with the time, then "General" for a General chat and "Not saved" for one kept in memory only; a chat whose answer is being written leads that line with an 8px rule-green pip (read out as "Writing…"). Hover fills band; the open chat fills band-deep. A chat being deleted reads "Deleted" and Undo for its five seconds, its title muted. With no chats yet, one muted line says "No chats yet." The list scrolls and fades out over its last 28px. As a column it is 15rem wide, one gutter from the thread, its rows' fills reaching 12px past its words toward the thread; it starts level with the title and lies on the pad with no fill and no line. As a panel, Chats in the head lays it over the page's right side from top to bottom, as wide as the rail (264px, 232px below 860px), on the pad's own ground with a 1px rail-edge line down its left and no shadow, 30px 18px in; its head adds a close icon button after New chat. Opening it moves the focus to the open chat's row; Escape, the close button or a chosen chat closes it, and the focus returns to Chats.

**Read out.** A screen reader hears "Writing…" when an answer starts and "Answer ready" when it lands, never its words as they arrive. In a talk it hears the state's word instead, what went wrong and how the talk ended, each once and all from the one live region; never the levels, and never that an answer said aloud is ready.

### Documents
The owner's documents, newest first, on a page on the pad with its own scroller, laid out as the Promises page is: the display title "Documents" with **Add files** at the head's end, a band-filled button drawn as the Assistant's head buttons are (13px semibold, a 16px plus, band-deep on hover). Each row is the name (body-strong, one line, cut with an ellipsis) over a 13px muted tabular line (type, pages or slides, "Added today"), then its state in 13px semibold ("Waiting", "Reading · page 34 of 120", "Understanding 40%", "Ready", "Couldn't read: …"), with "Search by words only until the AI engine runs" or "Updating for the new AI model" in 13px muted under Ready. State fills the row: band while it is read, band-deep when it failed, band on hover or focus otherwise. At the row's end are two quiet buttons, **Open** and **Remove**. Remove holds the row five seconds, as a chat's Delete does: the name goes muted, the line reads "Removed" (semibold) with Undo, which takes the focus; a row that leaves with the focus in it hands it to the title. Files that couldn't be added are listed in a band-deep notice under the head, one line each, read out as it fills. With no documents, one muted sentence says what to add. The rail item's icon is `DocumentIcon`, drawn as the other icons are, with "Ctrl D" beside it.

### Stamp (signature)
Provenance as a mark: a 2px rule-green bordered box, 7px radius, rotated -1.2deg, in rule green, with a caps first line ("written on this PC"), the model, and the number of points checked against the transcript, then, when the check removed any, how many ("3 points removed by the check"). Shown only once a note is settled. A stamp is Evra vouching for something on this PC, so first-run setup stamps twice: a one-line stamp, "Suggested for this PC" (4px 9px 3px), on the suggested setup, drawn in deep rule green on a chosen row; and, at the end, "Set up on this PC" with the note model and where it runs. Both are pressed in: each comes down from 1.4 times its size at -7deg and settles at -1.2deg over 460ms; on a narrow window it fades in flat.

### Banner
A notice that fills its row in band-deep, 10px radius, 12px 16px: a semibold message, an optional hint in ink at 80%, at most one primary action and an optional close.

### Settings
A page on the pad, never a dialog: the display title with a close icon button at the top right, then one row per setting on the timed rule. Closing it (or Esc) goes back to the page it was opened from, the Assistant's open chat too. Each row has a detent, a caps head in rule green, an optional 13px muted line and its control. Theme shows the window in miniature, drawn in each theme's own tokens (the `.light` and `.dark` scopes); Match Windows shows both, split on a diagonal. The chosen option fills band-deep with a check, hover fills band. The note model is a band-filled select; when Ollama can't be asked it is disabled, with the reason and a Check again link. Changes apply at once; one that could not be saved shows a banner. A setting appears only when its feature exists. AI models names the setup and the engine it runs on, or a run's progress in bytes, with one band button: Change setup, Set up AI models (after Set up later or Transcripts only) or Show setup (while a run is going, stopped or failed). With Evra's own engine, the note model's texts speak of it, never of starting Ollama or `ollama pull`.

Talk, shown once an AI model is set up, opens as one band row (30rem at most, 8px radius) until the voices are on this PC: a line at the left and one pad-filled button at the right. "The voices aren't downloaded yet." with Download voices and the size becomes the bytes so far over a 4px progress bar in rule green, with Stop; a failure turns the row band-deep, its reason in body-strong, with a primary Try again. The row keeps its height for a line and its bar, so the button stays under the pointer. Then two choices under 13px muted caps heads. Voice is one voice per 32px row, in two columns: the names, drawn as the themes are (band-deep with a check when chosen, band on hover), and beside each a band button with the play icon and Play. Hearing a voice doesn't choose it; while it is heard its button fills rule green and reads Stop, and why one can't be heard is a 13px muted line under them. Talk starts in is General or My meetings, side by side, drawn the same way. The voices' credits stand in About once they are here.

### First-run setup
Evra's first sheet: it looks at this PC, measures each setup against it, downloads only once the owner chooses, and stamps the result. Shown instead of the app until setup is done or put off, and opened again from Settings → AI models.

**The rail.** On first run the page has a rail of its own, drawn as the app's: the wordmark and claim at the top, and at the foot, in 13px rail ink, where the files come from (the claim stays on short windows too: this rail has the room the app's doesn't). Between them, the way through setup as an ordered list named Setup: Look at this PC, Choose a setup, Download, Check it works, Ready to record. Each is a 40px row (10px radius, 15px semibold) with a 16px mark. Waiting: rail-ink words and a hollow 10px square. Current: the rail-well fill, ink words, a solid rule-green square that pulses every 1.6s while a run downloads, and aria-current. Done: ink words and a rule-green check that draws itself in. Stopped or failed: the current row with a rail-ink square that doesn't pulse. A 2px line joins the marks, in rail edge where setup hasn't been and in rule green as far as it has got, drawn on over 600ms. From Settings the page sits on the pad beside the app's own rail, with a close icon button at the top right and where the files come from under the rows.

**The sheet and its bar.** The pad scrolls, its last 28px fading out, above a bar that doesn't: the page's actions are always in view, as the Assistant's box is. Each phase comes in with the 6px fade-up and gives its heading the focus.

**Choosing.** The display title "Set up Evra", the lead, then three rows on the timed rule. On a short window, and always on the welcome card (620px at most), the lead is read out only and the rows close up, so the suggested setup and its fit are in the first view.
- *This PC:* three facts, each a 16px rule-green icon (a graphics card, a memory stick, a disk) and semibold words: the card with its graphics memory (the size kept on the line of the card name's last word), memory as sold (Windows' figure rounded up to an even number of GB) and the free disk. They arrive 90ms apart, landing at 800 weight and settling to 600.
- *Choose a setup:* a radiogroup of rows (11px radius, 14px 12px 15px): hover fills band, the chosen one band-deep; one this PC can't run, or the disk has no room for, is muted, with no hover, and can't be chosen. Each row has a tick box (the Done box at 20px), the setup's name in caps at 28px, and what it gives in 15px ink at 85%. Beside them (under them on a list narrower than 40rem) is its fit: a 13px caps label (Graphics memory, or Memory when it runs on the processor), "{need} of {have} GB" in 13px semibold tabular figures, a 6px meter (band-deep, pad on the chosen row) filled rule green to the share it takes, how quick a note is there, and the facts line (model · Downloads size · Needs size free when the disk is short). A setup this PC can't run fills its meter in muted ink, says "Needs {n} GB" and then what this PC has instead: its graphics memory, no graphics card for AI, or a processor too old. On band-deep, the quiet lines are ink at 80%. The suggested setup carries the one-line stamp. Rows arrive 90ms apart and each fit fills over 800ms as its row lands. The radio is named by the setup's name alone; its stamp, blurb and fit describe it.
- *AI engine:* one line on the engine Evra uses (its own copy and its download, or the Ollama already on this PC); when an installed Ollama isn't running, a 13px muted line says so, with Check again.

While the PC is looked at, each row holds a skeleton in band at its final height, breathing only when motion is allowed, and one status line says so to a screen reader. The bar holds Go ("Set up {name}"), the chosen setup's download in 13px muted tabular figures, and on first run "Set up later" as a quiet button at its far end; a refusal shows as a banner above them.

**Running.** "Setting up {name}", the share of all downloads in the timer style (28px condensed bold, tabular figures) with "X of Y · time left" beside it and a 6px meter under them (named All downloads), then the steps on the rule, in a list named for what setup downloads and checks. Each step has its name (and model), a 13px muted line on what it is for, and its size at the right; on a failed step, filled band-deep, those quiet lines are ink at 80%. The rule is rule green at 30%, drawn solid down to each finished step over 600ms as its check draws itself in. Each step's state is read out after its name, and the active one is the current step. The active step fills band (8px radius, as a sheet row) and pulses its square, a 28px stretch runs down the faint rule below it, and a download shows a 4px meter with "X of Y · Z/s" at the right. Stop is a band button, with "Stopping keeps what's downloaded." beside it.

**The end.** "Evra is ready", with the stamp pressed in at the top right: "Set up on this PC", the note model, and where it runs (on the graphics card, partly on it, or on the processor). The lead says what that means for each note; a banner offers the lighter setup when the check was slow; Go reads "Start using Evra" (from Settings, "Done" with no arrow). A failure or a stop is one banner with one action (Try again, Resume), the steps under it, and Choose another setup and Set up later as quiet buttons in the bar.

With transcripts only, chosen or put off, a meeting's note tab says no AI model is set up, in muted ink, with "Set up AI models" as a band button where Write note would be; Settings shows no Note model row. The Ask tab and the Assistant say the same before anything is typed ("Asking needs an AI model, and none is set up."), the button standing where the form would; the starter questions are left out. An empty Promises page says promises come from notes, with the same button.

### Welcome card
On first run Evra opens its main window with the welcome over it, as other apps set up inside their own window: a card centred on the app, which is dimmed and can't be used until the welcome leaves. The card is 920 by 620, or the window less 24px each side when the window is smaller, with a 12px radius, on the pad. Around it a scrim dims the app, ink at 45% (black at 55% in dark) with a 6px blur, there from the first frame so the app never shows undimmed. The card's edge is a 1px rail-edge line, never a shadow (Elevation & Depth). It is a modal dialog named "Welcome to Evra": the focus goes into it, the app's shortcuts wait, and when it leaves the focus goes to the app's greeting. It comes in as a page does, up 6px over 260ms, and leaves as the scrim fades over 260ms while the card rises 6px.

**The cover.** The whole card in the rail's green, with the 2px rule down it, drawn down over 900ms as the card opens. Across the rule, as a point and its quote sit across it: on one side the cover name with the claim under it, right-aligned to the rule; on the other a 15px lead, the three things to do (semibold, each with its 10px detent on the rule, arriving 90ms apart) and Get started (Go). Get started lifts the cover: its foot rises over the top in 720ms, as a top-bound pad's cover goes, and the first sheet is already under it, with the focus in the name. With reduced motion the cover is simply gone. On a window 860px wide or less, the cover pads 32px, keeps 28px each side of the rule, and its name shrinks with the window to no less than 88px.

**The sheets.** First-run setup's rail and frame (the sheet, its bar). The rail lists seven steps: Your name, Your microphone, then setup's five. Where the files come from shows from setup on. A sheet starts 30px down (20px on a short window), as any sheet does, and fades in over its first 8px as it fades out above its bar. Its scroller starts 12px down, the card's corner radius, so the scrollbar clears the rounded corner; the page itself still starts 30px down.
- *Your name:* "What should Evra call you?", then the name in the typed name's type on a band well (56px tall, 10px radius). With no name saved, the well starts from the name Windows has for the owner, all of it selected so typing replaces it: never an email address or a DOMAIN\user sign-in, and never over anything already typed. Once cleared and saved empty, it stays cleared on the way back. A 13px muted line under it says that the name stays on this PC (for Windows' name, that it is the name in Windows, to keep or change), or, if it couldn't be saved, that it wasn't. Below, the theme as in Settings (a caps head in rule green, its line, the three miniatures), applied at once. Continue (Go) saves the name, empty or not.
- *Your microphone:* "Can Evra hear you?", the lead, and the Microphone select (the band select, as wide as the meter). Then the level as 28 detents (10px, 6px apart; on a narrower card only the gaps close up) along a faint rule (rule green at 30%). Hollow, they wait as the rail's marks do, outlined in rule green at 80% (3:1 or more on the pad in both themes); lit, they fill as its current one. They fill from the left, rise at once and fall gently. Under them, "Listening…" with the listening dot, and once it has heard about a quarter of a second of sound at a speaking level in all, a check drawn in and "Evra hears you." A microphone that can't be opened, or 6 seconds without a sound, gets a banner with "Open microphone settings". Then Continue, and Back as a quiet button at the bar's end.
- *Setup:* setup's own pages, with Back to the microphone beside "Set up later"; the end reads "Evra is ready, {name}", and Go reads "Start using Evra". Start using Evra and Set up later close the card, and the app is under it.

The main window's first page greets by the name: "{name}, press Record when the call starts." Under its steps it lists the rail's three chords in the rail's order: Ctrl K (Search your meetings), Ctrl J (Assistant) and Ctrl , (Settings).

### App icon
`src/evra/ui/app.ico`: "Evra" in the app's own brush lettering, redrawn from Yellowtail (the E's tail runs on into the v; the E's middle stroke is longer), in pad paper on a forest tile that runs #4a9a70 to #2e6b4b from the top left. Below 64px it is the E alone on a plate aligned to whole pixels; from 64px up, the whole name (DECISIONS D27).

### Wordmark
The app name at the top of the rail, in the app icon's brush lettering (`frontend/src/components/Wordmark.tsx`): one drawn path, 35px tall (the E stands 34px), in the text colour, so it is ink on the light rail and pale on the dark one. Its left edge is the claim's, 18px in; the claim sits 9px below it. It is read out as the app's name, which comes from the bridge (DECISIONS D28).

### Icons
Authored inline SVG at 16px with a single 1.5px round-capped stroke in the text colour. The Assistant adds four in the same hand: a speech bubble with two lines inside (the rail item and Chats), a plus (New chat), a circular arrow (Regenerate) and a down arrow (Jump to latest, drawn at 12px, as the Steps chevron is). First-run setup adds four: a graphics card, a memory stick and a disk (This PC's facts, in rule green), and a right arrow (after Go's words). The check's stroke has a path length of 1, so it can draw itself in.

## Do's and Don'ts

### Do:
- **Do** put every note point on the same row as the words it came from, across the 2px rule-green centre rule.
- **Do** show hover, focus, progress, failure and selection by filling the whole row or block (band, band-deep, pad).
- **Do** keep Libre Franklin at 15px/23px for reading and 13px for metadata, and use the condensed bold uppercase face (0.05em) for titles, heads, speakers and labels. Code in a General answer is the one exception: the system monospace at 13px.
- **Do** use tabular figures for every time, duration and count.
- **Do** keep motion on cubic-bezier(0.16, 1, 0.3, 1) at 140ms for state changes, and wrap anything longer in a reduced-motion check. The set: buttons move 1px down while pressed; a meeting, Settings, the Assistant and the welcome fade up 6px over 260ms when they open; the welcome steps follow 90ms apart; the recording pip and the listening dot pulse every 1.6s. On first-run setup, the stamps press in, each setup's fit fills as its row arrives, checks draw themselves in over 320ms, This PC's facts land heavy and settle, the rule (in the rail and down the steps) is drawn on over 600ms as each step is done, and the step coming in pulses its mark. On the welcome card, which comes in as a page does and leaves as the scrim fades over 260ms while it rises 6px, the rule is drawn down the cover over 900ms, Get started lifts the cover over 720ms, and the microphone's detents light within 90ms. Nothing moves because the pad scrolled.
- **Do** give every token its dark value under the same name, and check both modes.

### Don't:
- **Don't** use red for anything but recording; errors and failures fill band-deep.
- **Don't** mark state with a thin outline; the only outlines are the focus ring and the rule-green marks drawn in the rule's own line (time tabs, Jump to latest, stamp, keyboard hint, the Done box and setup's tick box and waiting marks).
- **Don't** add drop shadows or floating cards. The welcome card is the one card over the app, and it has no shadow.
- **Don't** put a small label above a heading.
- **Don't** add text sizes between 13px and 15px or above 15px for reading text.
