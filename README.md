<img src="web/logo.png" width="120" align="right" alt="">

# Eldenmuni

A live map and status window for *Elden Ring* that sits on your second monitor while you play.

It uses the game's own map, shows where you are, what you've already found and what's still out there, and tells you what a boss is weak to when you walk into its arena. It only reads from the game. Nothing in the game, its files or your save gets changed.

**[Download the latest release](../../releases/latest)**: unzip it, start the game, double-click `Eldenmuni.exe`.

> [!WARNING]
> **Easy Anti-Cheat has to be off.** Eldenmuni reads the game's memory, and it won't do that while EAC is running (it just tells you EAC is on and waits). Play offline with EAC disabled, for example through Seamless Coop's `ersc_launcher.exe`. Don't use it in the normal online mode. You use it at your own risk.

## What it shows

- **The real in-game map**, uncovered by the map fragments you actually own. The Lands Between, the Underground and, with the DLC, the Realm of Shadow.
- **Cave maps.** The game has no maps for caves, catacombs, tunnels, hero's graves and divine towers, so Eldenmuni draws one from the cave's own walkable area. When you walk in, it switches to the cave's floor plan. Your floor is bright, the floors below are darker and the ones above are see-through. On the world map, the entrance shows what's still inside (a living boss, how many items are left).
- **Every Site of Grace, boss and item pickup** (about 2,400 of them), marked as done or still open. This comes straight from the game's flags, so it's always your real progress.
- **Three views**, switched with `V`: everything, only what's still open, or only what you've done. Undiscovered graces are greyed out, living bosses glow red, items still lying around sparkle.
- **Item filter.** Pick one kind of item, like Golden Seeds, Sacred Tears, Smithing Stones, Bell Bearings, Spirit Ashes or map fragments, and the map shows only those, with how many are still out there.
- **Next open grace, boss and item** with direction and distance, plus a list of what's still open within 1 km.
- **Journal**: every boss sorted by region in the order you'd usually get there, with a rough level and the runes it drops. Every cave, catacomb and tunnel with its boss and how many items you've picked up, like "Tombsward Cave 2 / 6". Click a line and the map jumps there.
- **Merchants and NPCs**: every merchant (Kalé, the nomadic ones, the twin maiden husks and so on) on the map, and the spots where each character can show up during their quest.
- **Enemies around you** as small red dots, with a health ring once you've hit them. Only the ones in the area you're in, so a cave next to you doesn't spill its enemies onto the surface.
- **Explored ground.** Eldenmuni remembers where each of your characters has walked, across sessions. Turn on "Explored" and everything you haven't been to yet gets darker. For a character you played before installing this, the area around every grace you've found, item you've picked up and boss you've beaten counts as explored too.
- **Boss info** as soon as you're standing at a living boss: its HP live, runes, a level you should roughly be, how much damage it takes from each damage type, which status effects work, its phases and a short tactic. When it dies you get a little banner.
- **Your character**: level, runes, how many levels the runes you carry would buy and how many you still need for the next one, HP/FP/stamina, flasks, attributes and equipment with the game's icons.
- **Your inventory** with search and categories.
- **Lost runes**: after you die, the bloodstain shows up on the map with the amount and how far away it is. It goes away once you pick the runes up.
- **Co-op**: if you play with someone (Seamless Coop for example), they show up on the map with name, level, HP, distance and a trail, and you get a tab with their stats and gear. If you play alone, none of that shows.
- **This session**: how long you've been playing, deaths, runes earned and dropped, and which bosses, items and graces you got since you opened the window.
- Your own notes on the map (right-click), trails, follow mode and a search.
- **Phone or tablet**: click "Phone" at the top of the side panel and turn it on. You get an address you can open on any phone or tablet in the same Wi-Fi. It's off by default. While it's on, anyone in your network can look at the map, but nobody can change anything. Windows asks once whether Python may use the network; allow it for private networks.

## First start

The first time, Eldenmuni reads the map, graces, items and icons from your own game install. That takes 1 to 2 minutes and happens once (and again after a game patch). No game files come with the download.

The window opens on your second monitor, or on your main one if you only have one. In exclusive fullscreen, clicking into the window minimizes the game. That's just how Windows handles fullscreen. With follow mode on you don't need to click anything.

Windows might say "Windows protected your PC" because the EXE isn't signed. Click "More info" and then "Run anyway".

Your notes, settings, explored ground and the last bloodstain are kept in `app\cache`. To update, unzip the new version over the old folder and they stay.

If it can't find your game, put the path of your `...\ELDEN RING\Game` folder into `app\gamepath.txt`.

Close the window and Eldenmuni shuts itself down after a few minutes.

## Controls

| | |
|---|---|
| Mouse wheel | Zoom |
| Drag | Move the map |
| `F` | Follow you on/off (click a partner to follow them instead) |
| `V` | All / Open / Done |
| Right-click the map | Add a note, right-click it again to delete it |
| Click a marker | Details |
| Phone / tablet | Drag with one finger, pinch to zoom, tap for details |

## What you need

- Windows 10 or 11
- *Elden Ring* on Steam, current version (tested with `eldenring.exe` 2.7.2.0). Older or newer versions may use different memory layouts and might not connect.
- Microsoft Edge (comes with Windows). The window is an Edge app window.
- Easy Anti-Cheat turned off

## Running from source

You need Python 3.10 or newer with Pillow and zstandard.

```powershell
pip install pillow zstandard
pythonw companion.py
```

`python tools\package.py` builds the portable `dist\Eldenmuni.zip` with its own small Python runtime and the launcher EXE.

Under the hood it's a small local web server on `127.0.0.1:47811` and a browser window. The phone view is a second listener on port 47813 that only answers read requests, and only while you have it turned on. On first start it unpacks the game's archives and reads the regulation params, map data, texts, icons and map tiles into `app\cache`. While you play it finds the game's managers by byte pattern and reads positions, stats, inventory, event flags and the enemies loaded around you. It never writes.

## Thanks

The offsets and file formats are based on community work, mainly the [Elden Ring Practice Tool](https://github.com/veeenu/eldenring-practice-tool), [fromsoftware-rs](https://github.com/vswarte/fromsoftware-rs), [SoulsFormats](https://github.com/JKAnderson/SoulsFormats) and [Paramdex](https://github.com/soulsmods/Paramdex).

*Elden Ring* and everything from it belongs to FromSoftware and Bandai Namco. This is a fan project and isn't affiliated with them. Everything you see in the window comes from your own copy of the game.

## License

[MIT](LICENSE)
