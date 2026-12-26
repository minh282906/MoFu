# MoFu: user guide

[Back to the README](../README.md)

## Usage

1. **Open a chapter:** open a folder, or drag a folder or images onto the window (single images can also be opened).
2. **Read:** read the whole chapter (2 or more pages) or read/reread the current page. While a chapter is being read the page buttons are locked, but the thumbnail column still scrolls; results appear when it finishes or when you pause it.
3. **Read one more area:** drag around the text that was missed (plain dragging can be turned on in Settings), adjust the selection — click to select, drag inside to move, drag edge handles to resize, drag the 4 corner dots independently to fit slanted/3D perspective planes, drag just outside a corner to rotate (`Shift` snaps every 15°, and angles near 0°/±90°/180° snap cleanly), or <kbd>Ctrl</kbd> + click to select multiple boxes and delete them together — then run *Read marked areas* (rotated and 3D-quad results also keep tight polygon overlays on the page; a *Stop* button appears when several are being read). Turning on **Settings → General → Developer mode** also adds **Add without OCR** (saves the hand-drawn box/quad directly as an editable line) and **Adjust box** (re-shape an existing result box without losing its text) so you can label or contribute `.mofu` + image datasets directly in the app (see [Contributing data](CONTRIBUTING_DATA.md)).
4. **Fix by hand:** click a box on the page or a line number to select a line and edit it in place (the line being edited shows its `《》`). You can select contiguous or separate rows to reorder or delete together, drag the number column to sort, and undo/redo per page within the session.
5. **Furigana, translations & notes:** the **ふり** button shows or hides furigana. Under each line you can type a translation or a note (select a line to see the empty field; the notes button on the toolbar opens the field for every line). Notes are saved with their lines, survive rereading the page, and appear in `.mofu` and `.txt` files. MoFu does not translate.
6. **Save:** saves `<folder name>.txt` directly into the chapter folder using your chosen text style in Settings (with or without furigana; if the images come from several folders, it asks where to save). Clicking the Save button on the toolbar opens a menu with **Save .txt**, **Save .txt as…**, and **Save project (.mofu)** — a file next to the images that keeps the text and your edits and updates itself from then on. The app also recognises pages it has read by their content, even if you rename or move them.
7. **Updates:** when there is a new version the app says so once at start (*Later* means it will not mention that version again); the **Version** section on the start screen shows the version and checks again, with a dot while a newer one exists. Regular code-only updates are about 100 MB (the models stay); releases that update bundled models (such as `0.2.0`) carry and replace those models automatically.

Furigana format in files: `漢字《かんじ》`; when a reading covers several characters in a row, `｜` marks where the base text starts, for example `｜今世《こんせ》のわたし`.

## Shortcuts & actions

### Open, read & save

| Shortcut / Action | Description |
| :--- | :--- |
| <kbd>Ctrl</kbd>+<kbd>O</kbd> / <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>O</kbd> (or drag & drop) | Open chapter folder / Open single images |
| <kbd>F5</kbd> / <kbd>Shift</kbd>+<kbd>F5</kbd> / <kbd>F6</kbd> | Read unread pages (2+ pages) / Read all pages again / Read or reread current page |
| <kbd>S</kbd> (or row **SFX** chip) | Toggle selected line(s) between dialogue and SFX (toggling off restores previous slot in session) |
| Click filename in bottom bar | Reveal the current image file in File Explorer |
| <kbd>Shift</kbd> + drag (or <kbd>M</kbd>) | Mark a missed text area on the page |
| Drag box / edges / 4 corners / outer corner | Move, resize, warp 4 corners for 3D perspective, or rotate a marked area (hold <kbd>Shift</kbd> while rotating for 15° steps) |
| <kbd>Ctrl</kbd> + click boxes, then <kbd>Delete</kbd> | Select multiple marked areas and remove them together |
| <kbd>Space</kbd> / <kbd>Esc</kbd> | Read marked areas / Clear marked areas (or clear row selection) |
| <kbd>Ctrl</kbd>+<kbd>S</kbd> / <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>S</kbd> | Save `<folder name>.txt` using Settings style / **Save .txt as…** |
| <kbd>Ctrl</kbd>+<kbd>,</kbd> | Open Settings |

### Editing lines

| Shortcut / Action | Description |
| :--- | :--- |
| <kbd>↑</kbd> / <kbd>↓</kbd> | Move between dialogue lines |
| <kbd>Shift</kbd> + click or <kbd>Shift</kbd>+<kbd>↑</kbd> / <kbd>↓</kbd> | Select a range of rows (<kbd>Ctrl</kbd> + click picks separate rows) |
| <kbd>Enter</kbd> (or click text / double-click) | Edit in place (shows `《》`); while editing: <kbd>Enter</kbd> saves & exits, <kbd>Esc</kbd> discards |
| <kbd>Shift</kbd>+<kbd>Enter</kbd> | Insert a line break inside the current row (dialogue or note) |
| <kbd>Backspace</kbd> (at start of line) | Merge with the previous row |
| <kbd>G</kbd> (with several rows selected) | Group the rows into one item while their boxes stay apart on the page; press again to ungroup |
| <kbd>Ctrl</kbd>+<kbd>Enter</kbd> | Add a new line |
| <kbd>Ctrl</kbd>+<kbd>↑</kbd> / <kbd>Ctrl</kbd>+<kbd>↓</kbd> or drag number column | Reorder selected row / selection group |
| <kbd>Delete</kbd> / <kbd>Ctrl</kbd>+<kbd>Delete</kbd> | Delete selected row or selection group |
| <kbd>Ctrl</kbd>+<kbd>Z</kbd> / <kbd>Ctrl</kbd>+<kbd>Y</kbd> (<kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>Z</kbd>) | Undo / Redo (kept per page during the session) |
| Right-click a line | Copy line as plain text (without `｜《》`) |

### Navigation & display

| Shortcut / Action | Description |
| :--- | :--- |
| <kbd>←</kbd> / <kbd>→</kbd> | Previous / Next page |
| <kbd>Ctrl</kbd>+<kbd>G</kbd> | Open quick page grid |
| <kbd>Ctrl</kbd>+<kbd>B</kbd> | Show / hide thumbnail sidebar |
| <kbd>R</kbd> / <kbd>B</kbd> | Toggle furigana (**ふり**) / Show or hide text boxes on the page |
| <kbd>Ctrl</kbd>+<kbd>+</kbd> / <kbd>Ctrl</kbd>+<kbd>-</kbd> / <kbd>Ctrl</kbd>+<kbd>0</kbd> | Zoom in / Zoom out / Fit page (or mouse wheel / drag image) |
| <kbd>Ctrl</kbd> + mouse wheel (over line list) | Change dialogue list text size |
| <kbd>Ctrl</kbd>+<kbd>T</kbd> / <kbd>F11</kbd> | Toggle light or dark theme / Full screen |

## Browser mode

Press the **globe icon** on the toolbar to move the interface into your default browser. Your browser extensions work there, for example **Yomitan, Jiten Reader** or a link to **Anki**, however you like to read and learn.

- The page opens at `mofu.localhost`, with a small window that has a button back to the app window; closing the small window quits MoFu.
- One click only selects a line (so you can highlight and look words up); to edit, **double-click** or press `Enter`. You can switch between **Single click** and **Double-click** in **Settings → General → Interaction → Edit a line** (available in both the app window and the browser; the browser defaults to double-click).
- The models still run inside MoFu on your computer, and the page is reachable only from that computer.
- Dragging in folders or images works too. A browser does not say where a file is, so MoFu opens the original when it already knows that folder (or the one beside it); otherwise it keeps a copy and asks where to save.
