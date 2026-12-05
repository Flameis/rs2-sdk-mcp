# rs2-sdk MCP server

An MCP server for the Rising Storm 2 SDK.

- Drives the SDK editor: commands, menus, dialogs, maps, builds, Kismet, screenshots.
- Runs any commandlet: compile, cook, BatchExport, and the rest.
- Imports and exports content, reads packages and the SDK's script source.
- Edits ini files, launches the game and the dedicated server.
- Manages SDK frontend profiles and Workshop uploads.
- Windows only. Python standard library only, nothing to install.

## Setup

1. Install Python 3.10 or newer and put it on PATH.
2. Copy `rs2mcp.config.example.json` to `rs2mcp.config.json` and edit it (see [Config](#config)).
3. Register the server with Claude Code:
   - In this folder, `.mcp.json` registers it automatically.
   - From any project:

     ```powershell
     claude mcp add --scope user rs2-sdk -- python "<this folder>\server.py"
     ```

4. Check it works: `python -m rs2mcp --list` prints the tools.

## Config

`rs2mcp.config.json` sits next to `server.py`. Git ignores it.

```json
{
  "game_root": "C:/Program Files (x86)/Steam/steamapps/common/Rising Storm 2",
  "server_root": "C:/RS2Server",
  "umodel": "C:/Tools/umodel/umodel_64.exe",
  "steamcmd": "C:/Tools/steamcmd/steamcmd.exe",
  "blender": "C:/Program Files/Blender Foundation/Blender/blender.exe",
  "steam_user": "your_steam_login",
  "workshop_staging": "C:/Tools/Workshop",
  "editor_mode": "hidden",
  "editor_lease_minutes": 15,
  "show_commandlet_console": false
}
```

- Every key is optional. Delete a key to use its default or auto-discovery.
- `game_root`: the RS2 install. Found from your Steam libraries if omitted.
- `server_root`: the dedicated server install.
- `umodel`, `steamcmd`, `blender`: paths to those tools, only needed by the tools that use them.
- `steam_user`: the account steamcmd has a saved login for. No password is stored or passed.
- `workshop_staging`: where Workshop items are staged before upload.
- `src_dir`: mod source folder. Defaults to `ModPackagesInPath` in `ROEditor.ini`.
- `editor_mode`: `"hidden"` (default) or `"visible"`.
  - Hidden: the editor runs with no windows on screen. Every tool works this way.
  - Visible: the normal editor, for working by hand alongside the tools.
  - `editor_visibility` toggles it at any time; `editor_start(hidden=...)` overrides it per start.
- `editor_lease_minutes`: how long an unused editor lease lasts (see [One driver at a time](#one-driver-at-a-time)).
- `show_commandlet_console`: `true` shows the engine console while commandlets run. Default `false`, no window.
- Environment variables `RS2MCP_<KEY>` (upper case) override the file.

## Tools

| Area | Tools |
|---|---|
| Editor | `editor_status`, `editor_start`, `editor_stop`, `editor_visibility`, `editor_lock`, `editor_command`, `editor_wait_idle`, `editor_dialogs`, `editor_answer_dialog`, `editor_windows`, `editor_menu`, `editor_menu_invoke`, `editor_load_map`, `editor_save_map`, `editor_import_t3d`, `editor_export_t3d`, `editor_build`, `editor_map_check`, `editor_kismet`, `editor_screenshot`, `editor_screenshots`, `editor_click_viewport`, `editor_controls`, `editor_click_control` |
| Content in the editor | `asset_import`, `asset_create`, `asset_factories`, `package_save`, `object_list`, `object_dump`, `object_export` |
| Content offline | `package_find`, `package_info`, `package_object`, `umodel_list`, `umodel_export`, `mesh_file_info`, `anim_set_from_psa`, `obj_to_ase` |
| Commandlets | `commandlet_list`, `commandlet_help`, `commandlet_run`, `script_compile`, `cook_content`, `diff_packages`, `tagged_props`, `batch_export` |
| Jobs | `job_status`, `job_wait`, `job_list`, `job_cancel` |
| Config | `config_files`, `config_read`, `config_set`, `mod_packages` |
| Source and reference | `source_search`, `source_class`, `source_subclasses`, `sdk_reference`, `mod_list`, `mod_create` |
| Running | `game_launch`, `game_wait`, `game_stop`, `server_launch`, `server_stop`, `sdk_processes`, `log_list`, `log_read`, `sdk_tool_launch`, `sdk_environment` |
| Publishing | `frontend_profiles`, `frontend_profile`, `frontend_profile_set`, `workshop_item_file`, `workshop_stage`, `workshop_upload` |
| Headless (experimental) | `helper_install`, `headless_exec`, `headless_import` |

Notes:

- Long commandlets return a job id. Follow up with `job_wait`.
- Headless tools did not work on the test install: commandlet mode does not load mod scripts from Documents.
- `workshop_upload` publishes to Steam and needs `confirm=true`.

## What shows on screen

- **Commandlets**: nothing. They run hidden with `-unattended`.
- **Editor work** in hidden mode: nothing, apart from a fraction of a second of progress boxes. Dialogs that need an answer are always shown.
- **Screenshots** of a hidden editor: the window renders invisibly (fully transparent, click-through) so the viewport can draw.
- **Offline tools**: no SDK process at all.
- Hidden mode only touches the editor this server started. An editor you opened yourself is left alone.

## One driver at a time

- Several sessions can load the server, but only one may drive the editor.
- A lease file (`%LOCALAPPDATA%\rs2mcp\editor-lock.json`) records the holder.
- Other processes can read editor state but are refused input.
- The lease frees when the holder stops the editor, releases it, exits, or leaves it unused for `editor_lease_minutes`.
- `editor_lock take` forces it over, interrupting the other session.
- Set `RS2MCP_OWNER` to give a script's lease a readable name.

## Safeguards

- **Dialogs**: known prompts are answered; unknown ones are reported, and a run stops if one stays open for 2 minutes.
- **Unknown commandlet names** make the engine start the game instead; the run is stopped when the log shows it.
- **Saves** wait for the editor to be idle and send nothing until the save and its garbage collection finish.
- **Autosave** is always turned off, in the ini and in the live menu.
- **Package names**: imports, creates and saves refuse to overwrite a package that exists on disk unless told to.
- **Re-imports** overwrite existing assets only as `if_exists` says.
- **Kismet** is closed before map load or import, and T3D files with a `Begin MapPackage` block are refused (both crash the editor).
- **steamcmd** login prompts stop an upload with instructions instead of hanging.

## Not supported

The SDK offers no scriptable way to do these:

- FBX import through the command box. Use PSK for skeletal meshes, OBJ or ASE for static meshes.
- PSA import in the editor. Use `anim_set_from_psa`, which writes the AnimSet package directly.
- Editing asset properties after creation (material parameters, mesh materials, sockets, physics assets).
- Loading an existing package into the editor by command.
- Console commands in a running game client.

## Tests

- Run `python tests/run.py <suite> [<suite> ...]`.
- Suites: `offline`, `ini`, `editor`, `content`, `commandlets`, `anim`, `publish`.
- `offline` needs no SDK process. `editor` needs a running editor and writes test packages to `C:\rs2probe`.

## Layout

| Path | What |
|---|---|
| `server.py` | launcher |
| `rs2mcp/protocol.py` | MCP over stdio, tool registry |
| `rs2mcp/env.py` | paths and config |
| `rs2mcp/editor.py` | the running editor |
| `rs2mcp/proc.py` | jobs, commandlet runner, launches |
| `rs2mcp/win32.py` | windows, dialogs, menus, keys, capture |
| `rs2mcp/convert.py` | OBJ to ASE |
| `rs2mcp/tools/` | the tools |
| `rs2mcp/vendor/` | package reader, PSK reader, AnimSet writer |
| `tests/` | test runner and scripts |
