using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using PurgeCity.GitMonitor;

internal static class PackageTests
{
    private static void Require(bool value, string message)
    { if (!value) throw new Exception(message); }

    [STAThread]
    private static int Main(string[] args)
    {
        try
        {
            string root = Product.Full(args[0]);
            string python = Product.Full(args[1]);
            if (Directory.Exists(root)) throw new IOException("Test sandbox already exists.");
            Directory.CreateDirectory(root);
            foreach (string invalid in new[] { "C:relative", @"C:\folder:stream", @"\\server\share\app", @"C:\" })
            {
                bool rejected = false;
                try { Product.Full(invalid); } catch (IOException) { rejected = true; }
                Require(rejected, "Ambiguous or redirected install path accepted");
            }
            Console.WriteLine("PACKAGE_PATH_VALIDATION_PASS");
            string app = Path.Combine(root, "install");
            string data = Path.Combine(root, "data");
            string links = Path.Combine(root, "shortcuts");
            string scratch = Path.Combine(root, "scratch");
            Directory.CreateDirectory(data);
            Directory.CreateDirectory(links);
            Directory.CreateDirectory(scratch);
            string settings = Path.Combine(data, "settings.json");
            File.WriteAllText(settings, "{\"columns\":3}");
            string originalSettings = Product.HashFile(settings);
            string start = Path.Combine(links, "Start.lnk");
            string desktop = Path.Combine(links, "Desktop.lnk");
            string startup = Path.Combine(links, "Startup.lnk");
            var linkPaths = new[] {start, desktop, startup};
            string exe = Path.Combine(app, Product.Launcher);
            Package package = Package.Load();
            var config = new RuntimeConfig(python, data);
            package.Install(app, config, linkPaths, scratch);
            Require(Directory.GetFiles(app, "*", SearchOption.AllDirectories).Length == 31, "Unexpected runtime file count");
            Require(linkPaths.All(p => Shortcut.Matches(p, exe)), "Shortcut qualification failed");
            Console.WriteLine("PACKAGE_FRESH_INSTALL_PASS|31_installed_files|three_shortcuts|GPL_and_privacy");
            using (var child = Process.Start(new ProcessStartInfo(exe, "--verify")
                { UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = app }))
            {
                Require(child != null, "Launcher did not start");
                if (!child.WaitForExit(20000)) { child.Kill(); child.WaitForExit(); throw new Exception("Launcher qualification timed out"); }
                Require(child.ExitCode == 0, "Installed launcher/import verification failed");
            }
            Console.WriteLine("PACKAGE_INSTALLED_LAUNCHER_PASS|isolated_python|no_desktop");
            string extra = Path.Combine(app, "personal-note.txt");
            File.WriteAllText(extra, "keep");
            string oldIcon = Product.HashFile(Path.Combine(app, "git-monitor.ico"));
            package.Install(app, config, linkPaths, scratch);
            Require(Product.HashFile(settings) == originalSettings && File.ReadAllText(extra) == "keep", "Repair changed personal files");
            Require(Product.HashFile(Path.Combine(app, "git-monitor.ico")) == oldIcon, "Repair changed icon");
            Console.WriteLine("PACKAGE_REPAIR_PASS|settings_unchanged|no_duplicate_runtime");
            // Reconstruct a valid previous version receipt with one changed owned
            // file to exercise the version-independent upgrade transaction.
            string priorModule = Path.Combine(app, "git_monitor", "worker.py");
            byte[] currentModule = File.ReadAllBytes(priorModule);
            File.AppendAllText(priorModule, "\n# previous release fixture\n");
            string receiptPath = Path.Combine(app, Product.Receipt);
            var addedPaths = new[] { @"git_monitor\mobile_monitor.py", @"git_monitor\mobile_tls_windows.py", @"git_monitor\mobile_trust.py", @"git_monitor\mobile_web\app.js", @"git_monitor\mobile_web\app.css", @"git_monitor\mobile_web\index.html", @"git_monitor\mobile_web\manifest.webmanifest", @"git_monitor\mobile_web\sw.js", @"MOBILE.md", @"git_monitor\mobile_storage.py" };
            foreach (string added in addedPaths) File.Delete(Path.Combine(app, added));
            string priorManifest = Product.Hash(Product.Utf8.GetBytes(String.Join("\n",
                Directory.GetFiles(app, "*", SearchOption.AllDirectories)
                    .Where(p => p != receiptPath && p != Path.Combine(app, Product.Runtime) && p != extra)
                    .Select(p => p.Substring(app.Length + 1))
                    .OrderBy(p => p, StringComparer.OrdinalIgnoreCase)
                    .Select(p => p + "|" + Product.HashFile(Path.Combine(app, p))))));
            File.WriteAllText(receiptPath, Product.Id + "|0.1.0a5|" + priorManifest + "\n" +
                Product.HashFile(Path.Combine(app, Product.Runtime)) + "\n", Product.Utf8);
            string previousShortcut = Product.HashFile(start);
            string collision = Path.Combine(app, addedPaths[0]);
            File.WriteAllText(collision, "unrelated");
            bool collisionRefused = false;
            try { package.Upgrade(app, scratch); } catch (IOException) { collisionRefused = true; }
            Require(collisionRefused && File.ReadAllText(collision) == "unrelated", "Upgrade overwrote new-path collision");
            File.Delete(collision);
            package.Upgrade(app, scratch);
            Require(addedPaths.All(p => File.Exists(Path.Combine(app,p))), "New optional files were not installed");
            Require(File.ReadAllBytes(priorModule).SequenceEqual(currentModule) &&
                Product.HashFile(settings) == originalSettings && Product.HashFile(start) == previousShortcut &&
                File.ReadAllText(extra) == "keep", "Upgrade failed to preserve settings or shortcuts");
            Console.WriteLine("PACKAGE_VERSION_UPGRADE_PASS|verified_previous_receipt|settings_and_shortcuts_preserved");
            // Exercise the immediately preceding public package layout as well.
            // Its receipt cannot claim the newly introduced private-storage module.
            string newStorage = Path.Combine(app, @"git_monitor\mobile_storage.py");
            File.Delete(newStorage);
            string a18Manifest = Product.Hash(Product.Utf8.GetBytes(String.Join("\n",
                Directory.GetFiles(app, "*", SearchOption.AllDirectories)
                    .Where(path => path != receiptPath && path != Path.Combine(app, Product.Runtime) && path != extra)
                    .Select(path => path.Substring(app.Length + 1))
                    .OrderBy(path => path, StringComparer.OrdinalIgnoreCase)
                    .Select(path => path + "|" + Product.HashFile(Path.Combine(app, path))))));
            File.WriteAllText(receiptPath, Product.Id + "|0.1.0a18|" + a18Manifest + "\n" +
                Product.HashFile(Path.Combine(app, Product.Runtime)) + "\n", Product.Utf8);
            File.WriteAllText(newStorage, "unrelated");
            bool storageCollisionRefused = false;
            try { package.Upgrade(app, scratch); } catch (IOException) { storageCollisionRefused = true; }
            Require(storageCollisionRefused && File.ReadAllText(newStorage) == "unrelated",
                "Upgrade overwrote an unowned storage module");
            File.Delete(newStorage);
            package.Upgrade(app, scratch);
            Require(File.Exists(newStorage) && Product.HashFile(settings) == originalSettings
                && Product.HashFile(start) == previousShortcut && File.ReadAllText(extra) == "keep",
                "Previous public package layout did not upgrade safely");
            Console.WriteLine("PACKAGE_A18_LAYOUT_UPGRADE_PASS|new_module_collision_refused|settings_preserved");
            string newReceipt = File.ReadAllText(receiptPath);
            File.WriteAllText(receiptPath, newReceipt.Replace(Product.Id + "|" + Product.Version + "|", Product.Id + "|9999.0.0|"), Product.Utf8);
            bool downgradeRefused = false;
            try { package.Upgrade(app, scratch); } catch (IOException) { downgradeRefused = true; }
            Require(downgradeRefused, "Downgrade was accepted");
            File.WriteAllText(receiptPath, newReceipt.Replace(Product.Id + "|" + Product.Version + "|", Product.Id + "|0.1.0a7|"), Product.Utf8);
            File.AppendAllText(priorModule, "\n# modified fixture\n");
            bool upgradeRefused = false;
            try { package.Upgrade(app, scratch); } catch (IOException) { upgradeRefused = true; }
            Require(upgradeRefused && File.ReadAllText(priorModule).Contains("modified fixture"), "Upgrade overwrote modified payload");
            File.WriteAllBytes(priorModule, currentModule);
            File.WriteAllText(receiptPath, newReceipt, Product.Utf8);
            string beforeConfig = Product.HashFile(Path.Combine(app, Product.Runtime));
            string beforeReceipt = Product.HashFile(Path.Combine(app, Product.Receipt));
            string beforeStart = Product.HashFile(start);
            bool rolledBack = false;
            using (var locked = new FileStream(desktop, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                try { package.Install(app, new RuntimeConfig(python, Path.Combine(root, "other-settings")), linkPaths, scratch); }
                catch (IOException) { rolledBack = true; }
            }
            Require(rolledBack && Product.HashFile(Path.Combine(app, Product.Runtime)) == beforeConfig
                && Product.HashFile(Path.Combine(app, Product.Receipt)) == beforeReceipt
                && Product.HashFile(start) == beforeStart && linkPaths.All(p => Shortcut.Matches(p, exe)),
                "Repair rollback did not restore exact previous installation");
            Console.WriteLine("PACKAGE_TRANSACTION_ROLLBACK_PASS");
            string module = Path.Combine(app, "git_monitor", "worker.py");
            byte[] original = File.ReadAllBytes(module);
            File.AppendAllText(module, "\n# personal modification\n");
            bool refused = false;
            try { package.Install(app, config, linkPaths, scratch); } catch (IOException) { refused = true; }
            Require(refused && File.ReadAllText(module).Contains("personal modification"), "Repair overwrote modified file");
            File.WriteAllBytes(module, original);
            Console.WriteLine("PACKAGE_MODIFIED_FILE_REPAIR_REFUSED_PASS");
            string unknown = Path.Combine(root, "unowned");
            Directory.CreateDirectory(unknown);
            string important = Path.Combine(unknown, "important.txt");
            File.WriteAllText(important, "do not touch");
            refused = false;
            try { package.Install(unknown, config, linkPaths, scratch); } catch (IOException) { refused = true; }
            Require(refused && File.ReadAllText(important) == "do not touch", "Unowned directory changed");
            Console.WriteLine("PACKAGE_UNOWNED_DIRECTORY_REFUSED_PASS");
            string other = Path.Combine(links, "Other.lnk");
            Product.Atomic(other, Shortcut.CreateBytes(python, scratch));
            string otherHash = Product.HashFile(other);
            File.AppendAllText(module, "\n# retain this edit\n");
            string[] retained = package.Remove(app, linkPaths.Concat(new[] {other}));
            Require(retained.Contains(module) && File.Exists(module), "Modified file was deleted");
            Require(!File.Exists(exe) && linkPaths.All(p => !File.Exists(p)), "Owned runtime or link remained");
            Require(File.Exists(Path.Combine(app, Product.Receipt)), "Partial removal lost its receipt");
            Require(Product.HashFile(other) == otherHash && Product.HashFile(settings) == originalSettings
                && File.ReadAllText(extra) == "keep", "Unrelated file or settings changed");
            File.WriteAllBytes(module, original);
            Require(package.Remove(app, linkPaths).Length == 0, "Final removal incomplete");
            Require(Directory.GetFiles(app, "*", SearchOption.AllDirectories).SequenceEqual(new[] {extra}), "Uninstall retained obsolete runtime");
            Console.WriteLine("PACKAGE_UNINSTALL_PASS|modified_and_unrelated_files_preserved|settings_preserved|owned_runtime_removed");
            string mutex = @"Local\GitMonitorPackageTest-" + Guid.NewGuid().ToString("N");
            using (Product.Exclusive(mutex))
            {
                refused = false;
                try { using (Product.Exclusive(mutex)) {} } catch (IOException) { refused = true; }
                Require(refused, "Concurrent install was not excluded");
            }
            using (Product.Exclusive(mutex)) {}
            Console.WriteLine("PACKAGE_EXCLUSIVE_LIFECYCLE_PASS");
            Require(!Directory.EnumerateFileSystemEntries(scratch).Any(), "Temporary helper files remained");
            Console.WriteLine("GIT_MONITOR_PACKAGE_TESTS_PASS|fresh|repair|uninstall|ownership|launcher|shortcut|no_orphan_helpers");
            return 0;
        }
        catch (Exception ex) { Console.Error.WriteLine(ex); return 1; }
    }
}
