# rs2-sdk MCP server

An MCP server for the Rising Storm 2 SDK. It drives the SDK editor, runs every commandlet, imports and exports
content, reads packages and the SDK's script source, edits ini files, launches the game and the dedicated server,
and handles SDK frontend profiles and Workshop uploads. Python standard library only (no installs), Windows only.

Everything here was found through the SDK's own interfaces: the `help` commandlet, the editor's command box and
native menus, the shipped UnrealScript source and inis, and runtime tests. The binary was not disassembled or
string-scanned. What was tested and how it behaved: [docs/findings.md](docs/findings.md) (also served to the
client as the resource `rs2sdk://findings`).

## Setup

1. Python 3.10 or newer on PATH.
2. Copy `rs2mcp.config.example.json` to `rs2mcp.config.json` (git ignores it) and set your paths (all optional; the game install and Documents folder are found by
   themselves): `game_root`, `server_root` (dedicated server), `umodel`, `steamcmd`, `blender`, `steam_user`
   (the account steamcmd has a saved login for; no password is ever stored or passed), `workshop_staging`,
   `src_dir` (defaults to `ModPackagesInPath` in ROEditor.ini), and how much shows on screen:
   - `editor_mode`: `"hidden"` (default) starts the editor with its windows hidden; every editor tool works that
     way, and `editor_visibility` shows or hides it at any time. `"visible"` starts the normal editor, for working
     in it by hand alongside the tools. `editor_start(hidden=...)` overrides it per start; an editor you opened
     yourself is left as it is.
   - `editor_lease_minutes`: how long an unused editor lease lasts (default 15; see "One driver at a time").
   - `show_commandlet_console`: `false` (default) runs commandlets (make, cook, BatchExport, ...) with no window at
     all; `true` shows the engine's console while they run.
   Environment variables `RS2MCP_<KEY>` override the file.
3. Register the server. In this folder Claude Code reads `.mcp.json`. To use it from any project:

```powershell
claude mcp add --scope user rs2-sdk -- python "<this folder>\server.py"
```

`python -m rs2mcp --list` (run in this folder) prints the tools. `tests/run.py` exercises them
(`offline`, `ini`, `editor` suites; `editor` needs a running editor and writes test packages to `C:\rs2probe`).

## Tools (78)

| Area | Tools |
|---|---|
| Editor | `editor_status`, `editor_start`, `editor_visibility`, `editor_lock`, `editor_stop`, `editor_command` (any command-box command), `editor_wait_idle`, `editor_dialogs`, `editor_answer_dialog`, `editor_windows`, `editor_menu`, `editor_menu_invoke`, `editor_load_map`, `editor_save_map`, `editor_import_t3d`, `editor_export_t3d`, `editor_build` (geometry, lighting as a job with Lightmass watching and a verdict, paths, cover, navmesh, all), `editor_map_check`, `editor_kismet` (open, close, paste T3D), `editor_screenshot`, `editor_screenshots` (a shot list in one call), `editor_click_viewport`, `editor_controls` (every panel, status-bar and toolbar button with id and tooltip name), `editor_click_control` (press one by name or id; autosave controls refused). Full surface map: `docs/editor-surface.md` |
| Content in the editor | `asset_import` (TGA, PNG, WAV, PSK, ASE, OBJ via ASE; factory options on the line; `if_exists`), `asset_create` (*FactoryNew), `package_save`, `object_list`, `object_dump`, `object_export`, `asset_factories` |
| Content offline | `package_find`, `package_info`, `package_object`, `umodel_list`, `umodel_export` (meshes, animations, textures, sounds; skip flags for each kind, extra umodel switches), `mesh_file_info` (PSK/PSA), `anim_set_from_psa`, `obj_to_ase` |
| Commandlets | `commandlet_list` (live `help list`), `commandlet_help`, `commandlet_run` (any commandlet, as a job), `script_compile` (make; `packages=` compiles only those, ROEditor.ini restored byte for byte), `cook_content` (brewcontent), `diff_packages`, `tagged_props`, `batch_export`, `job_status`, `job_wait`, `job_list`, `job_cancel` |
| Config | `config_files`, `config_read`, `config_set` (keeps encoding and line endings, backup first), `mod_packages` |
| Source and reference | `source_search`, `source_class`, `source_subclasses`, `sdk_reference` (exec commands, Kismet nodes, placeable classes, config variables, commandlets, editor commands, key bindings, live menus, factories), `mod_list`, `mod_create` |
| Running | `game_launch` (VNGame.exe or start_protected_game.exe, hidden or not), `game_wait` (log regex with a silence watchdog), `game_stop`, `server_launch`, `server_stop`, `sdk_processes`, `log_list`, `log_read`, `sdk_tool_launch` (SDK frontend, UnrealFrontend, CookerSync, package diff, UnrealLoc, stats viewers, Swarm, Workshop tools), `sdk_environment` |
| Headless (experimental) | `helper_install`, `headless_exec`, `headless_import`: editor command files run by a helper commandlet (the EXECFILE route). Did not work on this install: commandlet mode does not load mod scripts from Documents, so the engine starts the game instead (detected and stopped). May work on a separate SDK install. |
| Publishing | `frontend_profiles`, `frontend_profile`, `frontend_profile_set`, `workshop_item_file`, `workshop_stage`, `workshop_upload` (needs `confirm=true`) |

## What shows on screen

- **Commandlets** (compile, cook, BatchExport, PkgInfo, every `commandlet_run`): nothing. They start hidden and run
  with `-unattended`, so no question can stop them; if the start-up script check ever fails again they run once more
  without it and the question is answered No.
- **Editor work** (imports, package saves, maps, builds, Kismet, screenshots) needs the editor process. In hidden mode
  its windows stay hidden; a background watcher hides windows commands open. Hidden mode belongs to the one editor
  process this server started (or hid with `editor_visibility`): the watcher never touches another editor, such as
  one launched from the SDK frontend, and hidden mode ends when that process exits or `editor_stop` closes it
  (tests/test_hider.py). Measured over import, Kismet,
  screenshot, Build Geometry and Map Check: 0.55 s of the "Building Map..." progress box and 0.15 s of Kismet on
  screen, nothing else. Dialogs that need an answer are never hidden.
- **Screenshots** of a hidden editor (from this server or any other process): the window is shown on the primary
  monitor but invisible (layered at alpha 0, click-through, no taskbar button, bottom of the window stack), because
  a hidden or off-screen window does not render its Direct3D viewport. Hiders in every process leave such a window
  alone. A watcher sampling every 20 ms saw no editor window on the desktop during single shots, a batch, and a
  batch from a second process. Options: `viewport_only` (perspective viewport without toolbars), `width`/`height`
  (exact size of the captured area), `game_view` (G: hides editor sprites, volumes and paths), brightness
  mean/stddev per frame with `blank` (uniform and near black or white: not rendered, retried once) and
  `low_detail` (uniform mid-tone, can be a real view).
- **Offline tools** (package reading, umodel, PSA to AnimSet, inis, source search): no SDK process at all.

## One driver at a time (the editor lease)

Several Claude sessions and scripts can load this server at once, but only one may drive the SDK editor. A lease file
(`%LOCALAPPDATA%\rs2mcp\editor-lock.json`) records which process holds the editor. The process that starts or first
drives the editor takes it; in every other process the tools that send the editor input (commands, menus, imports,
saves, builds, Kismet, screenshots, clicks, dialog answers, visibility, stop) refuse with the holder's name. Reading
(status, dialogs, windows, menus, logs) is always allowed. The lease is free again when the holder calls `editor_stop`
or `editor_lock release`, its process ends, the editor exits, or it goes unused for `editor_lease_minutes`; long jobs
such as lighting keep it fresh. `editor_lock take` overrides a live holder, which interrupts that session: only on
the user's say-so. Set `RS2MCP_OWNER` in a script's environment to give its lease a readable name.

## How the risky parts are handled

- **Commandlets**: `help`'s "view help online?" is answered No; any other dialog is reported, and a run stops if one
  stays open for 2 minutes or its log goes silent. A name the engine does not know as a commandlet (including any
  UnrealScript commandlet on this SDK build) starts the game instead; the run is stopped when the log shows `LoadMap:`.
- **The editor** is started with `-forcelogflush` so command output can be read without posting FLUSHLOG. A
  FLUSHLOG queued behind a save ran inside it and the engine aborted. For an editor started some other way,
  FLUSHLOG is posted only after read-only queries.
- **Saving packages** waits for the editor to be idle, then sends the editor nothing until the save has finished,
  including the garbage collection after it (at least 3 s after the file is written, then 2 s of log silence). A
  message arriving during that collection aborted the editor with a large map loaded.
- **Autosave is always off**: `editor_start` sets `bAutoSaveEnable`, `bAutoSaveMaps` and `bAutoSaveContent` to False
  in `ROEditorUserSettings.ini` before starting the editor and unticks the live Autosave menu items after (also for
  an editor that was already running). A timed autosave is a save plus a garbage collection at a random moment.
- **Package names**: the editor cannot load a package by command (`OBJ LOAD` does nothing), so importing into
  the name of a package on disk would create an empty namesake and saving would replace the real file. Imports,
  creates and saves refuse that unless told otherwise.
- **Re-imports** answer the editor's "Overwrite existing file?" dialog only as `if_exists` says.
- **Uploads** publish to Steam: `workshop_upload` requires `confirm=true`, and steamcmd's password or Steam Guard
  prompt stops it with instructions instead of hanging.
- **Crash traps carried from earlier work**: Kismet is closed before MAP LOAD/IMPORT, and a T3D with a
  `Begin MapPackage` block is refused.

## Not covered (the SDK offers no scriptable way)

- FBX import through the command box ("Failed factoring" for Blender FBX 7.4). Use PSK for skeletal meshes and OBJ/ASE for static meshes.

- PSA import in the editor (AnimSet window only). `anim_set_from_psa` writes the AnimSet package directly.
- Editing asset properties after creation (material instance parents and parameters, mesh materials, sockets,
  physics assets): Content Browser property windows only; `SET` is refused in the editor.
- Loading an existing package into the editor by command.
- Console commands in a running game client (no input channel from outside).

## Layout

| Path | What |
|---|---|
| `server.py` | launcher (`python server.py`) |
| `rs2mcp/protocol.py` | MCP over stdio, tool registry and schemas |
| `rs2mcp/env.py` | paths and config |
| `rs2mcp/win32.py` | windows, dialogs, menus, clipboard, keys, capture (ctypes) |
| `rs2mcp/editor.py` | the running editor |
| `rs2mcp/proc.py` | jobs, commandlet runner, detached launches, logs |
| `rs2mcp/convert.py` | OBJ to ASE |
| `rs2mcp/tools/*.py` | the tools |
| `rs2mcp/vendor/` | `upk.py` (package reader), `psk.py` (PSK reader) and the AnimSet writer |
| `docs/findings.md` | test results on this SDK |
| `tests/` | test runner, stdio client, bisect scripts, Blender FBX export test |
