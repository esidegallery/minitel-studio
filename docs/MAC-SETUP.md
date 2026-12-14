# Minitel Studio on a Mac

Minitel Studio is a page editor for the Minitel. You draw a page in your web browser, then send
it to the Minitel through the USB sound card. These steps need no programming, and no
administrator password.

## 1. Install (once)

1. Open **Terminal**: press **⌘ Space**, type `Terminal`, press **Return**.
2. Copy this whole line, paste it into Terminal, and press **Return**:

   ```
   curl -fsSL https://raw.githubusercontent.com/esidegallery/minitel-studio/main/install/mac/install.sh | bash
   ```

3. Wait. The first time takes a few minutes, because it downloads Python and what Minitel
   Studio needs. When it is ready, the editor opens in your web browser by itself.
   The first time, Terminal may show a yellow warning, **"Failed to patch the install name of
   the dynamic library for …"**. It is harmless: ignore it.
4. If the Mac asks **"Terminal would like to access files in your Documents folder"**, click
   **OK**. Your pages are saved in *Documents → Minitel Studio → pages*.

The install puts a **Minitel Studio** icon on your Desktop.

## 2. Start it next time

- Double-click **Minitel Studio** on the Desktop. A Terminal window opens: **leave it open**
  while you work. The editor opens in your browser (Safari, Chrome or Edge).
- If the browser does not open by itself, go to **http://127.0.0.1:8370**.
- To stop Minitel Studio, close the Terminal window.
- Each start checks for a newer version and downloads it, so you always have Tim's latest fixes.
  Without internet it simply starts the version you already have.

## 3. Set up the sound card (once)

Any USB sound card works if it is wired to the Minitel like the usual one (the hxc2001 circuit).

1. Plug in the sound card, wired to the Minitel as before.
2. Open **Audio MIDI Setup**: press **⌘ Space**, type `Audio MIDI Setup`, press **Return**.
3. Click the sound card in the list on the left (the usual one is **USB PnP Sound Device**).
4. Click the **Output** tab and drag the **volume slider(s) all the way to the right** (100%).
   Set **Format** to **48,000 Hz** if it is not already.
5. You do not need to make the card your Mac's main speaker.

In the editor's bottom bar, **Audio:** names the sound card Minitel Studio sends to.

- The usual card, **USB PnP Sound Device**, is found by itself: **Audio:** says
  **USB PnP Sound Device (Core Audio, …)**.
- **For another card**, click **Audio:** in the bottom bar. A list of sound outputs opens. Click
  the card, then **Use this device**. Minitel Studio remembers it, even after it updates itself.
- If no card is chosen, **Send to Minitel** opens the same list first. If the chosen card is
  unplugged, the list says **"… not found"**: plug it in and click **Refresh**, or choose another.
- Minitel Studio never plays through the Mac's own speakers unless you choose them in the list.

## 4. Send a page to the Minitel

**The first test: the test card.**

1. Switch the Minitel on. The top-right corner of its screen shows **F**.
2. In the editor, click **Send test card** (top right).
3. A box appears. Click **OK**, then press **Connexion/Fin** on the Minitel within 5 seconds.
   The box counts down (5, 4, 3, 2, 1) while the Minitel hears the sound card's tone. **Cancel**
   stops it.
4. The Minitel should show **C**, and after a few seconds the page appears line by line. It
   takes about 16 seconds in all. The bottom bar shows **Minitel: connected**.
5. The same test card also appears in the **Virtual Minitel** window in the editor: this is
   what the Minitel *should* show.

**Your own pages.**

- Draw with the **Mosaic brush** (left button draws, right button or Alt erases), or pick the
  **Text** tool, click on the page and type. Choose colours on the right.
- With the Text tool you can also **paste** text (⌘V). It wraps to fit, and characters the
  Minitel does not have are changed (€ becomes EUR) or shown as a dotted box. Untick **Wrap
  whole words** (on the right) to break lines exactly at column 40 instead.
- The **Character brush** paints whole squares with one character: type a key or click a
  character on the right to choose it.
- With either brush, hold **Shift** and click to draw a straight line from the last point.
- **Trace image** (at the bottom of the right-hand panel): load a picture, or drag one onto the
  page, to draw over it. Choose Fit or Fill, its opacity and a blend mode (Multiply works well
  for dark lines on white). **⌥O** shows or hides it. It is only shown in the editor: it is never
  saved or sent, and it goes on New, Load or reload.
- Keyboard shortcuts for the tools: **⌥T** Text, **⌥B** Mosaic brush, **⌥H** Character brush,
  **⌥X** Eraser, **⌥P** Eyedropper (⌥ is the Option key).
- **Send to emulator** shows the page on the Virtual Minitel, at the Minitel's real speed.
- **Send to Minitel** sends it to the real one. The first time, the same box appears
  (OK, then Connexion/Fin). While the Minitel still shows C, more pages go straight through.
- **Hang up** stops sending: the Minitel goes back to F.
- **Save** keeps the page in your pages folder; **Load…** opens it again.

## 5. What to photograph and send to Tim

After the test card has finished on the Minitel:

1. **A photo of the Minitel screen**, straight on, the whole screen, without reflections.
2. **A screenshot of the editor** with the Virtual Minitel showing the same test card:
   press **⌘ Shift 3** (it saves to the Desktop).
3. **A screenshot of the Terminal window**: it shows the version and the sound card in use.

If Tim asks for **Test card 2**, click **Test card 2** (next to Send test card) and take the
same three pictures.

If something goes wrong, the same three pictures help most. Also note what the Minitel did:
did it show **C**? Did the page appear? Were there odd blocks or missing letters?

## If something goes wrong

| What you see | What to do |
|---|---|
| A list of sound outputs opens when you click Send, or the bottom bar says **Audio: … not found** in red | Plug in the sound card and click **Refresh**. Click the card in the list, then **Use this device**. No restart is needed. |
| The Minitel stays on **F**, or goes back to F | Click **OK** first, then press Connexion/Fin while the box counts down. Check the card's output volume is at maximum (section 3, step 4). Try again. |
| The box says it **cannot send to the Minitel** | Send Tim a screenshot of that box and of the Terminal window. |
| The Minitel shows **C** but the page has wrong blocks | Photograph it and send it to Tim, with the editor screenshot. |
| Terminal says **already running** | Minitel Studio is already open in another Terminal window: use that one, or close it and start again. |

## Uninstall

Delete the **MinitelStudio** folder in your home folder and the **Minitel Studio** icon on the
Desktop. Your pages stay in *Documents → Minitel Studio*.
