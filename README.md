# Evo Desktop UI for Windows 11

Evo turns a reactive motherboard into an interactive Windows 11 desktop. Launch apps from a themed Nav Bar, place shortcuts on the board, and switch windows from Evo’s status display. Run it on your primary monitor, a secondary monitor, or every connected display.

**Version 1.1.0** adds independently movable desktop panels, live window previews, and more Nav Bar controls.

[**Update history**](UPDATES.md) · [GitHub releases](https://github.com/PentakillMundo/evo-desktop-ui/releases)

## Full video preview

[Watch the full Evo Desktop UI preview on YouTube](https://youtu.be/VZJ5q9l2A6E)

## Screenshots

![Evo Desktop UI with the purple motherboard theme, Evo CPU emblem, bottom Nav Bar, and window switcher](assets/evo-purple-logo.png)

| Purple theme | RGB theme |
| --- | --- |
| ![Purple lighting and the idle Evo character](assets/evo-purple-idle.png) | ![RGB lighting and the idle Evo character](assets/evo-rgb-idle.png) |
| ![Purple Silent Work preview](assets/evo-purple-work.png) | ![RGB desktop with Power and Settings visible](assets/evo-rgb-controls.png) |

| RGB Silent Work | RGB Speaking | Circuit Brain |
| --- | --- | --- |
| ![RGB Silent Work preview with the Evo emblem](assets/evo-rgb-work.png) | ![RGB Speaking preview with Circuit Heart](assets/evo-rgb-voice.png) | ![RGB Silent Work preview with Circuit Brain](assets/evo-rgb-circuit-brain.png) |

| App navigation | System controls |
| --- | --- |
| **Favorites.** Open a section to browse shortcuts inside the CPU. ![Favorites open in the CPU](assets/desktop-favorites.png) | **Power.** Click the Evo character to reveal Power and Settings. ![Power options on the Evo board](assets/desktop-power.png) |
| **App search.** Open All Programs and type an app name. ![All Programs filtered to Chrome](assets/desktop-app-search.png) | **Desktop settings.** Position the Nav Bar and adjust quick-launch labels, grid snapping, locking, and icon size. ![Desktop settings page](assets/desktop-settings.png) |

**Appearance.** Set the Nav Bar’s background, icon color, and transparency.

![Nav Bar appearance settings](assets/desktop-appearance.png)

## What Evo can do

| Feature | What you can customize |
| --- | --- |
| Nav Bar | Create, rename, remove, restore, and drag to reorder sections. Place the bar above or below the CPU or at any screen edge. Adjust the bar’s size, tile background, transparency, and icon color. Optionally keep the Nav Bar above other windows. |
| App launcher | Browse and search Windows Start apps, keep favorites at the top, and add apps to sections or pin them as direct tiles. Launch with one click or Enter. App menus offer uninstall for uniquely matched registered uninstallers and a link to Windows Installed Apps. |
| Quick launch | Put app shortcuts anywhere on the board. Use free placement or grid snapping, lock positions, show or hide names, choose a 16–96 px icon size, and replace a shortcut’s Windows icon with a custom ICO. |
| Window switching | Click a running window’s icon in the bottom-right display to restore or switch to it. Hover for its full title and a live thumbnail when Windows provides one. Use the arrows or mouse wheel when the strip fills. Drag the grip to place the switcher on any monitor, then optionally lock it or keep it on top. |
| System status | View time, date, mute and volume status, and network connection status. Open Windows sound and network settings from their icons. The up arrow requests the native Windows notification overflow. |
| Desktop controls | Click Evo to reveal Power and Settings. Power offers supported actions such as lock, sleep, shut down, restart, and sign out, plus a shortcut to Windows Update. |
| Multi-monitor | Use the primary display, a specific monitor, or all connected displays. Choose borderless fullscreen or windowed mode. If a selected monitor is unavailable, Evo opens a recovery window on the primary display. |
| Taskbar replacement | Opt in under Settings → Desktop. Evo hides the Windows taskbar while it’s running and uses a separate helper to restore it when Evo exits. |
| Reactive visualizer | Pick a CPU character and theme. Tune brightness, tracers, idle expressions, travel paths, and activity effects. Optional ChatGPT Desktop and Codex detection, saved-window rules, and a music visualizer drive the original motherboard animations. |

Evo runs alongside Windows Explorer. The notification arrow uses Windows’ own tray UI and falls back to focusing the Windows notification area if direct activation is unavailable. Power actions that install pending Windows updates are handled through Windows Update.

## Install

1. Download or clone this repository into a permanent folder.
2. Run `setup-board.cmd`. Setup installs the Python and PySide6 runtime when needed, checks that Evo can render, and creates an optional current-user startup shortcut. Run `setup-board.cmd -SkipStartup` to skip the shortcut.
3. Run `start-board.cmd`. New setups open on the primary display. Use `start-board.cmd --windowed` for a windowed launch.

Click the CPU character and select **Settings**. Use **Desktop** for Nav Bar and quick-launch controls, **Display** for monitor placement, and **Colors and brightness** for the board palette and Nav Bar appearance.

### Keep window switching within reach

Drag the dotted grip on either the window switcher or the clock and status panel to float it anywhere on a connected monitor. Evo saves each position independently. Right-click either panel or open **Settings → Desktop** to lock it, keep it on top, or dock it back on the board. Hover a window icon for its full title and a Windows thumbnail. The title still appears when a thumbnail is unavailable. Each panel can also flip horizontally to suit its placement. In **Colors and brightness**, set each floating panel’s background color, transparency, and border color and width. The Nav Bar has separate size and always-on-top settings.

### Optional audio helper

The desktop and launcher work with the Python/PySide6 runtime. For audio-reactive effects from supported Windows processes, install Visual Studio Build Tools with **Desktop development with C++** and a Windows SDK. Open the **x64 Native Tools Command Prompt**, go to the project folder, and run `build-voice.cmd`. Relaunch Evo after `voice-probe.exe` is built.

## How Evo started

Evo began as [Evo Desktop AI Visualizer](https://github.com/PentakillMundo/evo-desktop-ai-visualizer), a second-screen motherboard display for ChatGPT Desktop. It grew from reactive lights and silent-work tracers into customizable characters, idle animations, app-driven effects, and music visualization. The desktop controls came next. The app launcher, Nav Bar, quick-launch shortcuts, window switcher, and system controls turned the motherboard into an interactive Windows desktop.

This repository starts a new version history at **1.0.0** for the desktop UI. The earlier visualizer remains the place to see where it started.

[Watch the original Evo Desktop AI Visualizer demo](https://youtu.be/zhvwaN5qHK4)

## Upcoming Updates

- Refine Evo’s interface, give each power action its own button, and refresh Settings while keeping it easy to navigate.
- Improve how Evo opens the Windows system tray’s hidden icons flyout.
- Add demo videos showing Evo in action, highlighting key features, and explaining how to customize your desktop.
- Add **Update Evo** to Settings so you can check for new GitHub releases, install an update, and restart Evo without manually replacing files.
