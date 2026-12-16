# MoFu: user guide

[Back to the README](../README.md)

## Usage

1. **Open a chapter:** `Ctrl+O`, or drag a folder or images onto the window (`Ctrl+Shift+O` opens single images).
2. **Read:** `F5` reads the whole chapter (when 2 or more pages are open), `F6` reads or rereads the current page. While a chapter is being read the page buttons are locked, but the thumbnail column still scrolls; results appear when it finishes or when you pause it.
3. **Read one more area:** `Shift` + drag around the text that was missed (Settings or `M` turns on plain dragging), then press `Space` (or *Read marked areas*; there is a *Stop* button when several are being read). `Esc` clears all marked areas.
4. **Fix by hand:** click a box on the page or a line number to select a line (`↑` / `↓` moves, `Shift` + click or `Shift` + `↑` / `↓` selects a range to move or delete together, `Ctrl` + click picks several separate lines); double-click, press `Enter` or click the text to edit in place (the line being edited shows its `《》`). While editing, `Enter` saves and returns to selecting, `Esc` discards what you typed, `Shift+Enter` splits the line at the cursor, `Backspace` at the start merges it with the line above. `Ctrl+↑/↓` or dragging the number column reorders; `Delete` / `Ctrl+Delete` removes the selected lines; `Ctrl+Z` / `Ctrl+Y` undo and redo.
5. **Furigana:** the **ふり** button (`R`) shows or hides it.
   - **Translations and notes:** you can type a translation or a note under each line (select a line to see the empty field; `Shift+Enter` for a new line; the notes button on the toolbar opens the field for every line). Notes are saved with their lines, survive rereading the page, and are in the .mofu and .txt files. MoFu does not translate.
6. **Save:** `Ctrl+S` saves `<folder name>.txt` directly into the chapter folder using your chosen text style in Settings (with or without furigana; if the images come from several folders, it asks where to save). `Ctrl+Shift+S` opens **Save .txt as…**, and clicking the Save button on the toolbar opens a menu with **Save .txt**, **Save .txt as…**, and **Save project (.mofu)** — a file next to the images that keeps the text and your edits and updates itself from then on. The app also recognises pages it has read by their content, even if you rename or move them.
7. **Updates:** when there is a new version the app says so once at start (*Later* means it will not mention that version again); the **Version** section on the start screen shows the version and checks again, with a dot while a newer one exists. An update package holds only the app (about 100 MB); the models stay.

Also: **right-click** a line to copy it as plain text (without `｜《》`), `←` / `→` changes page, `Ctrl+G` page grid, `Ctrl+wheel` list text size, `B` shows or hides boxes, `Ctrl+T` light or dark, `F11` full screen, `Ctrl+,` Settings.

Furigana format in files: `漢字《かんじ》`; when a reading covers several characters in a row, `｜` marks where the base text starts, for example `｜今世《こんせ》のわたし`.

## Browser mode

Press the **globe icon** on the toolbar to move the interface into your default browser. Your browser extensions work there, for example **Yomitan, Jiten Reader** or a link to **Anki**, however you like to read and learn.

- The page opens at `mofu.localhost`, with a small window that has a button back to the app window; closing the small window quits MoFu.
- One click only selects a line (so you can highlight and look words up); to edit, **double-click** or press `Enter`. You can switch between **Single click** and **Double-click** in **Settings → General → Interaction → Edit a line** (available in both the app window and the browser; the browser defaults to double-click).
- The models still run inside MoFu on your computer, and the page is reachable only from that computer.
- Dragging in folders or images works too. A browser does not say where a file is, so MoFu opens the original when it already knows that folder (or the one beside it); otherwise it keeps a copy and asks where to save.
