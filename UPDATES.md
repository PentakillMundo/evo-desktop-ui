# Evo Updates

This file records what changed in Evo Desktop UI, how to use new features, and any steps needed when upgrading.

For each user-facing change, add an entry under **Unreleased** in the same commit. Include what changed, where to find it in Evo, and any relevant upgrade steps or known limitations. When publishing a release, move those entries under its version and open a fresh **Unreleased** section.

## Unreleased

### Documentation

- Added the [full Evo Desktop UI video preview](https://youtu.be/VZJ5q9l2A6E) above the screenshot gallery in the README.

- Added a dedicated **Update history** link near the top of the README. This file now separates changes in progress from published releases and keeps the notes for every version in one place.


## 1.1.0

### Movable desktop panels

- The window switcher and the clock and status panel now move independently. Drag either grip to a new position, including onto another monitor, then lock the panel or keep it above other windows. Evo remembers each panel's position.
- Hover over a window tile to see the full title and a live Windows thumbnail when one is available.
- Customize each floating panel's background color, transparency, and border. Borders are off by default, and you can set a width and color for each panel.
- Flip either panel horizontally to reverse the window icon order or mirror the clock and status controls.

### Nav Bar

- Resize the Nav Bar from 65% to 140% and keep it on top independently of the window switcher.
- Find panel placement and order controls under **Settings → Desktop**, and panel appearance under **Colors and brightness**.

### Updating from 1.0.0

Close Evo before replacing the application files, then launch it again. User preferences are stored separately under `%LOCALAPPDATA%\EvoVisualizer` and carry over. If you keep your installation in a Git checkout, pull the update in that checkout. For a ZIP installation, extract the new version into a permanent folder and run `setup-board.cmd` again to point the sign-in shortcut at it.

## 1.0.0

First release of Evo Desktop UI for Windows 11. The version history restarts here for the desktop project.

- Customizable Nav Bar with six placements, draggable section ordering, direct shortcuts, and adjustable colors and transparency.
- Searchable app catalog, favorites, section shortcuts, and Windows uninstall integration.
- Draggable quick-launch icons with optional grid snapping, position lock, labels, adjustable icon size, and custom ICO files.
- Window switcher, clock, audio and network indicators, Windows notification overflow access, and optional taskbar replacement.
- CPU power and settings controls, primary and multi-monitor placement, and settings organized by feature.
- Retained the original reactive characters, circuit animation, app activity detection, and music visualization from Evo Desktop AI Visualizer.
