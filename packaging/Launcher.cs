using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using PurgeCity.GitMonitor;

[assembly: AssemblyTitle("Git Monitor")]
[assembly: AssemblyProduct("Git Monitor")]
[assembly: AssemblyDescription("Purge City Projects runner monitor")]
[assembly: AssemblyVersion(ReleaseVersion.Assembly)]
[assembly: AssemblyFileVersion(ReleaseVersion.File)]
[assembly: AssemblyInformationalVersion(ReleaseVersion.Text)]

internal static class Launcher
{
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    private static extern int SetCurrentProcessExplicitAppUserModelID(string appId);

    [STAThread]
    private static int Main(string[] args)
    {
        bool verify = args.Length == 1 && args[0] == "--verify";
        try
        {
            string root = Product.Full(AppDomain.CurrentDomain.BaseDirectory);
            if (args.Length != 0 && !verify) throw new IOException("Unsupported launcher arguments.");
            RuntimeConfig cfg = RuntimeConfig.Read(root);
            string console = Product.PythonConsole(cfg.Python);
            string script = Product.Child(root, "bootstrap.py");
            Product.NoRedirect(script);
            if (!File.Exists(script)) throw new IOException("Git Monitor files are missing.");
            if (!verify)
            {
                if (!Environment.UserInteractive || Process.GetCurrentProcess().SessionId == 0) return 2;
                // Avoid starting an additional Python process during setup
                // or while another monitor is active. The Python singleton
                // remains the authoritative second check after launch.
                System.Threading.Mutex existing;
                if (System.Threading.Mutex.TryOpenExisting(Product.MutexName, out existing))
                {
                    existing.Dispose();
                    return 0;
                }
                if (SetCurrentProcessExplicitAppUserModelID(Product.Id) < 0)
                    throw new IOException("Application identity failed.");
            }
            string command = "-I -B " + Product.Quote(script) +
                (verify ? " --help" : " --config-dir " + Product.Quote(cfg.Data));
            var start = new ProcessStartInfo(verify ? console : cfg.Python, command)
                { UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = root };
            using (var child = Process.Start(start))
            {
                if (child == null) throw new IOException("Git Monitor could not start.");
                if (verify)
                {
                    if (!child.WaitForExit(15000)) { child.Kill(); child.WaitForExit(); return 3; }
                    return child.ExitCode;
                }
                // The Python app owns its singleton and worker. No watchdog,
                // shell, permanent launcher loop, or additional service.
                return 0;
            }
        }
        catch (Exception ex)
        {
            if (!verify) BrandDialog.Show(null,"Git Monitor could not launch",ex.Message);
            return 1;
        }
    }
}
