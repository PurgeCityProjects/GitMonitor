using System;
using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Threading;

namespace PurgeCity.GitMonitor
{
    internal static class Product
    {
        public const string Id = "PurgeCityProjects.GitMonitor";
        public const string Version = ReleaseVersion.Text;
        public const string MutexName = @"Local\PurgeCityProjects.GitMonitor";
        public const string Launcher = "Git Monitor.exe";
        public const string Receipt = "install.receipt";
        public const string Runtime = "runtime.cfg";
        public static readonly Encoding Utf8 = new UTF8Encoding(false, true);

        public static string Full(string path)
        {
            if (String.IsNullOrWhiteSpace(path) || path.Length < 3 ||
                !Char.IsLetter(path[0]) || path[1] != ':' ||
                (path[2] != '\\' && path[2] != '/') ||
                path.IndexOf(':', 2) >= 0)
                throw new IOException("Choose an absolute local drive path; alternate streams are not supported.");
            string full = Path.GetFullPath(path);
            if (Equal(full.TrimEnd('\\'), Path.GetPathRoot(full).TrimEnd('\\')))
                throw new IOException("Choose a folder, not a drive root.");
            foreach (string part in full.Substring(3).Split('\\'))
                if (part.EndsWith(" ", StringComparison.Ordinal) || part.EndsWith(".", StringComparison.Ordinal))
                    throw new IOException("Ambiguous Windows path.");
            return full.TrimEnd('\\', '/');
        }

        public static bool Equal(string a, string b)
        { return String.Equals(a, b, StringComparison.OrdinalIgnoreCase); }

        public static string Child(string root, string relative)
        {
            if (Path.IsPathRooted(relative)) throw new IOException("Invalid package path.");
            string path = Path.GetFullPath(Path.Combine(root, relative));
            if (!path.StartsWith(root + "\\", StringComparison.OrdinalIgnoreCase))
                throw new IOException("Path escapes installation directory.");
            return path;
        }

        public static void NoRedirect(string path)
        {
            for (string p = path; !String.IsNullOrEmpty(p); p = Path.GetDirectoryName(p))
            {
                try
                {
                    if ((File.GetAttributes(p) & FileAttributes.ReparsePoint) != 0)
                        throw new IOException("Redirected path is not supported: " + p);
                }
                catch (FileNotFoundException) {}
                catch (DirectoryNotFoundException) {}
            }
        }

        public static string Hash(byte[] bytes)
        {
            using (var sha = SHA256.Create())
                return BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-", "").ToLowerInvariant();
        }

        public static string HashFile(string path)
        {
            NoRedirect(path);
            using (var sha = SHA256.Create())
            using (var file = File.OpenRead(path))
                return BitConverter.ToString(sha.ComputeHash(file)).Replace("-", "").ToLowerInvariant();
        }

        public static byte[] ReadSmall(string path)
        {
            NoRedirect(path);
            if (new FileInfo(path).Length > 1024 * 1024)
                throw new IOException("Unexpected file size: " + path);
            return File.ReadAllBytes(path);
        }

        public static string Quote(string value)
        {
            if (value.IndexOf('"') >= 0 || value.IndexOf('\r') >= 0 || value.IndexOf('\n') >= 0)
                throw new IOException("Unsupported path characters.");
            return "\"" + value + "\"";
        }

        public static void Atomic(string path, byte[] data)
        {
            NoRedirect(path);
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            string temp = Path.Combine(Path.GetDirectoryName(path), ".gm-" + Guid.NewGuid().ToString("N"));
            try
            {
                using (var stream = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                {
                    stream.Write(data, 0, data.Length);
                    stream.Flush(true);
                }
                if (File.Exists(path)) File.Replace(temp, path, null);
                else File.Move(temp, path);
            }
            finally { if (File.Exists(temp)) File.Delete(temp); }
        }

        public static string PythonConsole(string pythonw)
        {
            pythonw = Full(pythonw);
            if (!Equal(Path.GetFileName(pythonw), "pythonw.exe") || !File.Exists(pythonw))
                throw new IOException("Select pythonw.exe from a Python 3.10+ installation.");
            string console = Path.Combine(Path.GetDirectoryName(pythonw), "python.exe");
            NoRedirect(pythonw);
            NoRedirect(console);
            if (!File.Exists(console)) throw new IOException("The matching python.exe is missing.");
            return console;
        }

        public static void ValidatePython(string pythonw)
        {
            string console = PythonConsole(pythonw);
            var start = new ProcessStartInfo(console,
                "-I -B -c \"import sys, tkinter; assert sys.version_info >= (3,10)\"")
                { UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = Path.GetDirectoryName(console) };
            using (var child = Process.Start(start))
            {
                if (child == null) throw new IOException("Python qualification could not start.");
                if (!child.WaitForExit(12000))
                {
                    child.Kill();
                    child.WaitForExit();
                    throw new IOException("Python qualification timed out.");
                }
                if (child.ExitCode != 0) throw new IOException("Python 3.10+ with Tk is required.");
            }
        }

        public static IDisposable Exclusive(string name)
        {
            bool created;
            var mutex = new Mutex(false, name, out created);
            if (!created)
            {
                mutex.Dispose();
                throw new IOException("Close Git Monitor before installing, repairing or removing it.");
            }
            return mutex;
        }
    }

    internal sealed class RuntimeConfig
    {
        public readonly string Python, Data;
        public RuntimeConfig(string python, string data)
        {
            Python = Product.Full(python);
            Data = Product.Full(data);
            Product.Quote(Python);
            Product.Quote(Data);
        }
        public byte[] Bytes()
        { return Product.Utf8.GetBytes(Python + "\n" + Data + "\n"); }
        public static RuntimeConfig Read(string root)
        {
            string[] lines = Product.Utf8.GetString(Product.ReadSmall(Product.Child(root, Product.Runtime)))
                .TrimEnd('\r', '\n').Split('\n');
            if (lines.Length != 2) throw new IOException("Invalid runtime configuration.");
            return new RuntimeConfig(lines[0].TrimEnd('\r'), lines[1].TrimEnd('\r'));
        }
    }
}
