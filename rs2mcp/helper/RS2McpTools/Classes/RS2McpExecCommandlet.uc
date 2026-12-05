// RS2McpExecCommandlet: runs an editor command file inside the editor engine with no editor window, so assets
// can be imported and packages saved from a script (used by the rs2-sdk MCP server, never shipped):
//   VNEditor.exe RS2McpTools.RS2McpExecCommandlet <command file> -nopause
// A commandlet has no world, so the editor's command handler is reached through the Actor default object's
// ConsoleCommand.
class RS2McpExecCommandlet extends Commandlet;

event int Main(string Params)
{
    local Actor A;
    local string Res;

    A = Actor(FindObject("Engine.Default__Actor", class'Actor'));
    if (A == None)
    {
        `log("RS2MCP: no Actor default object");
        return 1;
    }
    `log("RS2MCP: EXECFILE" @ Params);
    Res = A.ConsoleCommand("EXECFILE" @ Params);
    `log("RS2MCP: returned [" $ Res $ "]");
    return 0;
}

defaultproperties
{
    LogToConsole=true
}
