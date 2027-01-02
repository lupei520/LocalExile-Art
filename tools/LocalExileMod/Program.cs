using System.Text.Json;
using LocalExile.Client.Waypoint;

// Called only by localexile.py with a generated package and a specific Local Exile root.
// Keep the real Gateway script compiler and Waypoint binaries outside the source tree.
try
{
    if (args.Length != 5) throw new ArgumentException("expected action, mod id, package, game root, game.dll");
    var (action, id, package, root, game) = (args[0], args[1], args[2], args[3], args[4]);
    var installer = new WaypointModInstaller();
    var options = new InstallOptions { RebuildMergedCache = false, AllowConflicts = false, AllowRawAccess = false };
    if (action == "remove")
    {
        var removed = installer.Uninstall(id, root, options);
        if (!removed.Succeeded) throw new InvalidOperationException(removed.Message);
        Console.WriteLine(JsonSerializer.Serialize(new { id, action }));
        return 0;
    }
    var scripts = ModScripts.Sources(package);
    if (scripts.Length != 1 || Path.GetFileName(scripts[0]) != "Preview.cs")
        throw new InvalidDataException("Expected a single Preview.cs");
    var result = ModScripts.Compile(id, scripts, [File.ReadAllBytes(game)]);
    var audit = installer.AuditPackage(package, root, options);
    void Check(InstallAuditReport r)
    {
        if (r.ModId != id || !r.Succeeded || !r.Validation.IsValid || r.RawAccessRequested || !r.HasNativeClient
            || r.ReplacedStockPaths.Count != 0 || r.IsUpgrade)
            throw new InvalidDataException($"{r.FailureReason} " + string.Join("; ", r.Validation.Errors.Take(4)));
    }
    Check(audit);
    if (action == "install") Check(installer.Install(package, root, options));
    else if (action != "audit") throw new ArgumentException("Unknown action");
    Console.WriteLine(JsonSerializer.Serialize(new { id, action, compiledBytes = result.Dll.Length,
        warnings = audit.Validation.Warnings.Select(d => d.Code + ": " + d.Message).ToArray() }));
    return 0;
}
catch (Exception e)
{
    Console.Error.WriteLine(e.Message);
    return 1;
}
