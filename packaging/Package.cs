using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;

namespace PurgeCity.GitMonitor
{
    internal sealed class Package
    {
        // An archive entry or local receipt cannot expand this ownership list.
        private static readonly string[] LegacyOwned = {
            Product.Launcher, "bootstrap.py", "git-monitor.ico", "README.md",
            "LICENSE", "NOTICE.md", "BRANDING.md", "PRIVACY.md", "SIGNING.md",
            @"git_monitor\__init__.py", @"git_monitor\__main__.py",
            @"git_monitor\config.py", @"git_monitor\github.py",
            @"git_monitor\icon.py", @"git_monitor\monitor.py",
            @"git_monitor\ui.py", @"git_monitor\theme.py", @"git_monitor\windows.py", @"git_monitor\worker.py"
        };
        private static readonly string[] MobileOwned = {
            @"git_monitor\mobile_monitor.py",
            @"git_monitor\mobile_tls_windows.py",
            @"git_monitor\mobile_trust.py",
            @"git_monitor\mobile_web\app.js",
            @"git_monitor\mobile_web\app.css",
            @"git_monitor\mobile_web\index.html",
            @"git_monitor\mobile_web\manifest.webmanifest",
            @"git_monitor\mobile_web\sw.js",
            @"MOBILE.md"
        };
        private static readonly string[] PhoneStorageOwned = { @"git_monitor\mobile_storage.py" };
        private static readonly string[] BeforePhoneStorage = LegacyOwned.Concat(MobileOwned).ToArray();
        private static readonly string[] Owned = BeforePhoneStorage.Concat(PhoneStorageOwned).ToArray();
        private readonly Dictionary<string, byte[]> files;
        private readonly string receiptPrefix;
        private Package(Dictionary<string, byte[]> files)
        {
            this.files = files;
            receiptPrefix = Product.Id + "|" + Product.Version + "|" +
                Product.Hash(Product.Utf8.GetBytes(String.Join("\n", files.OrderBy(p => p.Key, StringComparer.OrdinalIgnoreCase)
                    .Select(p => p.Key + "|" + Product.Hash(p.Value))))) + "\n";
        }

        public static Package Load()
        {
            var files = new Dictionary<string, byte[]>(StringComparer.OrdinalIgnoreCase);
            using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("GitMonitor.Payload"))
            {
                if (stream == null) throw new IOException("Installer payload is missing.");
                using (var zip = new ZipArchive(stream, ZipArchiveMode.Read))
                {
                    foreach (var entry in zip.Entries)
                    {
                        string key = entry.FullName.Replace('/', '\\');
                        if (!Owned.Contains(key, StringComparer.OrdinalIgnoreCase) || files.ContainsKey(key)
                            || entry.Length <= 0 || entry.Length > 1024 * 1024)
                            throw new IOException("Unexpected package entry.");
                        using (var input = entry.Open())
                        using (var output = new MemoryStream())
                        {
                            input.CopyTo(output);
                            if (output.Length != entry.Length) throw new IOException("Truncated package file.");
                            files.Add(key, output.ToArray());
                        }
                    }
                }
            }
            if (files.Count != Owned.Length) throw new IOException("Incomplete package.");
            return new Package(files);
        }

        private string Root(string root)
        {
            root = Product.Full(root);
            Product.NoRedirect(root);
            return root;
        }

        private string ExistingReceipt(string root)
        {
            string path = Product.Child(root, Product.Receipt);
            if (!File.Exists(path)) return null;
            string content = Product.Utf8.GetString(Product.ReadSmall(path));
            if (!content.StartsWith(receiptPrefix, StringComparison.Ordinal))
                throw new IOException("Different package/version found. Remove it using its original Setup.");
            string hash = content.Substring(receiptPrefix.Length).TrimEnd('\n');
            if (hash.Length != 64 || hash.Any(c => !"0123456789abcdef".Contains(c)))
                throw new IOException("Invalid installation receipt.");
            return hash;
        }

        private static int[] VersionParts(string version)
        {
            var match = System.Text.RegularExpressions.Regex.Match(version,
                @"^([0-9]{1,4})\.([0-9]{1,4})\.([0-9]{1,4})(?:(a|b|rc)([0-9]{1,4}))?$");
            if (!match.Success) throw new IOException("Invalid package version.");
            string stage = match.Groups[4].Value;
            return new[] { Int32.Parse(match.Groups[1].Value), Int32.Parse(match.Groups[2].Value),
                Int32.Parse(match.Groups[3].Value), stage == "a" ? 0 : stage == "b" ? 1 : stage == "rc" ? 2 : 3,
                match.Groups[5].Success ? Int32.Parse(match.Groups[5].Value) : 0 };
        }

        private static bool IsBefore(string previous, string boundary)
        {
            int[] oldParts = VersionParts(previous), newParts = VersionParts(boundary);
            for (int i = 0; i < oldParts.Length; i++)
                if (oldParts[i] != newParts[i]) return oldParts[i] < newParts[i];
            return false;
        }

        private static string[] OwnedForVersion(string version)
        {
            if (IsBefore(version, "0.1.0a8")) return LegacyOwned;
            if (IsBefore(version, "0.1.0a19")) return BeforePhoneStorage;
            return Owned;
        }

        // Verify the previous complete owned payload against its original receipt.
        // Never infer ownership from file names alone. Keep settings and shortcuts.
        private Dictionary<string, string> UpgradeReceipt(string root, out string configHash)
        {
            configHash = null;
            string receipt = Product.Child(root, Product.Receipt);
            if (!File.Exists(receipt)) return null;
            string[] lines = Product.Utf8.GetString(Product.ReadSmall(receipt)).Split('\n');
            if (lines.Length != 3 || lines[2] != "") throw new IOException("Invalid upgrade receipt.");
            string[] identity = lines[0].Split('|');
            if (identity.Length != 3 || identity[0] != Product.Id ||
                !System.Text.RegularExpressions.Regex.IsMatch(identity[1], @"^[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}(?:(?:a|b|rc)[0-9]{1,4})?$") ||
                !System.Text.RegularExpressions.Regex.IsMatch(identity[2], "^[0-9a-f]{64}$") ||
                !System.Text.RegularExpressions.Regex.IsMatch(lines[1], "^[0-9a-f]{64}$"))
                throw new IOException("Unrecognized installation receipt.");
            if (!IsBefore(identity[1], Product.Version)) throw new IOException("An upgrade must use a newer version.");
            var hashes = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            // Select the fixed historical ownership list, not the files found on disk.
            // New paths must be absent; an unrelated file is never adopted.
            foreach (string relative in OwnedForVersion(identity[1]))
            {
                string path = Product.Child(root, relative);
                Product.NoRedirect(path);
                if (!File.Exists(path) || new FileInfo(path).Length > 1024 * 1024)
                    throw new IOException("Missing or changed previous package file: " + relative);
                hashes.Add(relative, Product.HashFile(path));
            }
            string manifest = Product.Hash(Product.Utf8.GetBytes(String.Join("\n",
                hashes.OrderBy(p => p.Key, StringComparer.OrdinalIgnoreCase).Select(p => p.Key + "|" + p.Value))));
            if (manifest != identity[2]) throw new IOException("Previous package was modified; upgrade refused.");
            configHash = lines[1];
            string config = Product.Child(root, Product.Runtime);
            if (!File.Exists(config) || Product.HashFile(config) != configHash)
                throw new IOException("Previous runtime configuration was modified.");
            return hashes;
        }

        private static void VerifyExisting(string path, string expected)
        {
            Product.NoRedirect(path);
            if (Directory.Exists(path)) throw new IOException("File path is a directory: " + path);
            if (File.Exists(path) && (expected == null || Product.HashFile(path) != expected))
                throw new IOException("Unowned or modified file preserved: " + path);
        }

        private static void RecordWrite(Dictionary<string, byte[]> before, List<string> changed, string path, byte[] data)
        {
            if (!before.ContainsKey(path)) before[path] = File.Exists(path) ? Product.ReadSmall(path) : null;
            Product.Atomic(path, data);
            changed.Add(path);
            if (Product.HashFile(path) != Product.Hash(data)) throw new IOException("Write verification failed: " + path);
        }

        private static void Rollback(Dictionary<string, byte[]> before, List<string> changed)
        {
            foreach (string path in changed.AsEnumerable().Reverse())
            {
                if (before[path] == null) { if (File.Exists(path)) File.Delete(path); }
                else Product.Atomic(path, before[path]);
            }
        }

        public void Install(string folder, RuntimeConfig config, IEnumerable<string> links, string scratch)
        {
            InstallCore(folder, config, links, scratch, false);
        }

        public void Upgrade(string folder, string scratch)
        {
            string root = Root(folder);
            InstallCore(root, RuntimeConfig.Read(root), new string[0], scratch, true);
        }

        private void InstallCore(string folder, RuntimeConfig config, IEnumerable<string> links, string scratch, bool upgrade)
        {
            string root = Root(folder);
            Product.NoRedirect(config.Data);
            if (Product.Equal(root, config.Data) || config.Data.StartsWith(root + "\\", StringComparison.OrdinalIgnoreCase)
                || root.StartsWith(config.Data + "\\", StringComparison.OrdinalIgnoreCase))
                throw new IOException("Installation and settings directories must be separate.");
            Product.ValidatePython(config.Python);
            string previous;
            Dictionary<string, string> oldHashes = null;
            if (upgrade)
            {
                oldHashes = UpgradeReceipt(root, out previous);
                if (oldHashes == null) throw new IOException("No verified installation to upgrade.");
            }
            else previous = ExistingReceipt(root);
            if (previous == null && Directory.Exists(root) && Directory.EnumerateFileSystemEntries(root).Any())
                throw new IOException("Choose an empty installation folder or an existing verified Git Monitor installation.");
            string exe = Product.Child(root, Product.Launcher);
            string cfg = Product.Child(root, Product.Runtime);
            string receipt = Product.Child(root, Product.Receipt);
            var linkPaths = links.Select(Product.Full).Distinct(StringComparer.OrdinalIgnoreCase).ToArray();
            foreach (var pair in files) VerifyExisting(Product.Child(root, pair.Key), previous == null ? null :
                (oldHashes == null ? Product.Hash(pair.Value) : (oldHashes.ContainsKey(pair.Key) ? oldHashes[pair.Key] : null)));
            VerifyExisting(cfg, previous);
            foreach (string link in linkPaths)
            {
                Product.NoRedirect(link);
                if (Directory.Exists(link) || (File.Exists(link) && !Shortcut.Matches(link, exe)))
                    throw new IOException("Unrelated shortcut preserved: " + link);
            }
            var before = new Dictionary<string, byte[]>(StringComparer.OrdinalIgnoreCase);
            var changed = new List<string>();
            try
            {
                foreach (var pair in files)
                {
                    string path = Product.Child(root, pair.Key);
                    // Do not rewrite unchanged files during repair or upgrade.
                    if (!File.Exists(path) || Product.HashFile(path) != Product.Hash(pair.Value))
                        RecordWrite(before, changed, path, pair.Value);
                }
                if (!File.Exists(cfg) || Product.HashFile(cfg) != Product.Hash(config.Bytes()))
                    RecordWrite(before, changed, cfg, config.Bytes());
                byte[] linkData = linkPaths.Length == 0 ? null : Shortcut.CreateBytes(exe, scratch);
                foreach (string link in linkPaths)
                {
                    RecordWrite(before, changed, link, linkData);
                    if (!Shortcut.Matches(link, exe)) throw new IOException("Installed shortcut verification failed.");
                }
                RecordWrite(before, changed, receipt, Product.Utf8.GetBytes(receiptPrefix + Product.Hash(config.Bytes()) + "\n"));
            }
            catch
            {
                Rollback(before, changed);
                RemoveEmpty(root);
                throw;
            }
        }

        public string[] Remove(string folder, IEnumerable<string> links)
        {
            string root = Root(folder);
            string configHash = ExistingReceipt(root);
            if (configHash == null) throw new IOException("This folder is not a recognized installation.");
            string exe = Product.Child(root, Product.Launcher);
            var preserved = new List<string>();
            // Resolve links while their target is still present. A missing
            // target on a subsequent partial removal is handled by RAWPATH.
            foreach (string link in links.Select(Product.Full).Distinct(StringComparer.OrdinalIgnoreCase))
            {
                try { if (File.Exists(link) && Shortcut.Matches(link, exe)) File.Delete(link); }
                catch (IOException) { preserved.Add(link); }
                catch (UnauthorizedAccessException) { preserved.Add(link); }
                catch (COMException) { preserved.Add(link); }
            }
            foreach (var pair in files) RemoveMatch(Product.Child(root, pair.Key), Product.Hash(pair.Value), preserved);
            RemoveMatch(Product.Child(root, Product.Runtime), configHash, preserved);
            if (preserved.Count == 0) File.Delete(Product.Child(root, Product.Receipt));
            RemoveEmpty(root);
            return preserved.ToArray();
        }

        private static void RemoveMatch(string path, string expected, List<string> preserved)
        {
            try
            {
                Product.NoRedirect(path);
                if (Directory.Exists(path)) { preserved.Add(path); return; }
                if (!File.Exists(path)) return;
                if (Product.HashFile(path) == expected) File.Delete(path);
                else preserved.Add(path);
            }
            catch (IOException) { preserved.Add(path); }
            catch (UnauthorizedAccessException) { preserved.Add(path); }
        }

        private static void RemoveEmpty(string root)
        {
            foreach (string dir in new[] { Product.Child(root, @"git_monitor\mobile_web"), Product.Child(root, "git_monitor"), root })
            {
                if (!Directory.Exists(dir)) continue;
                try
                {
                    Product.NoRedirect(dir);
                    if (!Directory.EnumerateFileSystemEntries(dir).Any()) Directory.Delete(dir);
                }
                catch (IOException) {}
                catch (UnauthorizedAccessException) {}
            }
        }
    }
}
