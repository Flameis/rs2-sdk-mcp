"""Entry point: python -m rs2mcp (stdio MCP server). `python -m rs2mcp --list` prints the tools."""
import sys
from . import __version__
from .protocol import serve, TOOLS
from .tools import editor_tools, content_tools, commandlet_tools, config_tools, source_tools, run_tools, publish_tools, headless_tools, control_tools  # noqa: F401 (register tools)

INSTRUCTIONS = """Rising Storm 2 SDK. Covers the live editor (command box, menus, dialogs, maps, builds, Kismet,
screenshots), asset import and creation (NEW <Factory> through the command box; textures, sounds, skeletal and
static meshes), AnimSets from PSA, package reading and umodel export, every commandlet (help list catalogue,
compile with make, cook with brewcontent), ini config, the SDK script source and reference tables, mod packages,
game and dedicated server launches, SDK frontend profiles and Workshop staging/upload.
Long commandlets return a job id: follow with job_wait. Read rs2sdk://findings for what was verified on this SDK.
Uploads publish to Steam: only with the user's explicit approval."""

if __name__ == '__main__':
    if '--list' in sys.argv:
        for n, t in TOOLS.items(): print('%-26s %s' % (n, t['def']['description'].split('\n')[0][:110]))
        print(len(TOOLS), 'tools')
    else:
        serve({'name': 'rs2-sdk', 'version': __version__, 'instructions': INSTRUCTIONS})
