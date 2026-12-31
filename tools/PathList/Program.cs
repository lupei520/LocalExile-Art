// Optional LocalExile adapter. Only list identifiers from the directory index.
using System.Text;
using GameServer.Data.Ggpk;
using PoEDataExtractor;

if (args.Length is < 2 or > 3) {
    Console.Error.WriteLine("PathList <client-directory> <output.txt> [local-decoder-worker]");
    return 2;
}
var output = Path.GetFullPath(args[1]);
Directory.CreateDirectory(Path.GetDirectoryName(output)!);
using var decoder = args.Length == 3 ? new NodeOodleDecoder("node", args[2]) : null;
using var game = GameFileSystem.Open(args[0], decoder);
var paths = new SortedSet<string>(StringComparer.Ordinal);
var scanned = 0;
foreach (string entry in game.EnumeratePaths()) {
    scanned++;
    string path = entry.Replace('\\', '/').ToLowerInvariant();
    if (Path.GetExtension(path) is ".epk" or ".pet" or ".trl" or ".fxgraph" or ".ao" or ".act" or ".ot" or ".aoc")
        paths.Add(path);
}
if (paths.Count == 0) throw new InvalidDataException("No paths found");
File.WriteAllLines(output+".tmp",paths,new UTF8Encoding(false));
File.Move(output+".tmp",output,true);
Console.WriteLine($"Enumerated {scanned:N0} names, retained {paths.Count:N0} candidate names.");
return 0;
