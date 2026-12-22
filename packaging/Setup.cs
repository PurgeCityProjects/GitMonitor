using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Windows.Forms;
using PurgeCity.GitMonitor;

[assembly: AssemblyTitle("Git Monitor Setup")]
[assembly: AssemblyProduct("Git Monitor")]
[assembly: AssemblyDescription("Install, repair or remove Git Monitor")]
[assembly: AssemblyVersion(ReleaseVersion.Assembly)]
[assembly: AssemblyFileVersion(ReleaseVersion.File)]
[assembly: AssemblyInformationalVersion(ReleaseVersion.Text)]

internal sealed class Setup : Form
{
    private readonly TextBox folder = new TextBox();
    private readonly TextBox data = new TextBox();
    private readonly TextBox python = new TextBox();
    private readonly CheckBox desktop = new CheckBox();
    private readonly CheckBox startup = new CheckBox();

    [STAThread]
    private static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new Setup());
    }

    private static string FindPython()
    {
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        var candidates = new List<string>();
        string programs = Path.Combine(local, @"Programs\Python");
        try
        {
            if (Directory.Exists(programs))
                foreach (string dir in Directory.GetDirectories(programs, "Python*"))
                    candidates.Add(Path.Combine(dir, "pythonw.exe"));
        }
        catch (IOException) {}
        foreach (string dir in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';'))
        {
            if (String.IsNullOrWhiteSpace(dir)) continue;
            try
            {
                string candidate = Product.Full(Path.Combine(dir.Trim('"'), "pythonw.exe"));
                if (!Product.Equal(Path.GetDirectoryName(candidate), Environment.CurrentDirectory))
                    candidates.Add(candidate);
            }
            catch (ArgumentException) {}
            catch (IOException) {}
        }
        foreach (string candidate in candidates)
            if (File.Exists(candidate) && File.Exists(Path.Combine(Path.GetDirectoryName(candidate), "python.exe")))
                return candidate;
        return "";
    }

    public Setup()
    {
        Text = "Git Monitor Setup | " + Product.Version;
        ClientSize = new Size(690, 450);
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        Font = new Font("Segoe UI", 10);
        BackColor = Brand.Background;
        ForeColor = Brand.Text;
        Icon = System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        folder.Text = Path.Combine(local, @"Programs\PurgeCityProjects\GitMonitor");
        data.Text = Path.Combine(local, @"PurgeCityProjects\GitMonitor");
        python.Text = FindPython();
        Controls.Add(new Panel { Dock=DockStyle.Top, Height=3, BackColor=Brand.Outline });
        var publisher=BrandDialog.Label("PURGE CITY PROJECTS",Brand.Outline,18,12,650,22);
        publisher.Font=new Font("Segoe UI",9,FontStyle.Bold);
        Controls.Add(publisher);
        var title=BrandDialog.Label("Git Monitor Setup",Brand.Accent,18,38,650,34);
        title.Font=new Font("Segoe UI",18,FontStyle.Bold);
        Controls.Add(title);
        Controls.Add(BrandDialog.Label("Install, repair or update "+Product.Version+" | Python 3.10+ with Tk required.",
            Brand.Muted,18,78,650,28));
        AddPath("Install folder", folder, 112, false);
        AddPath("Settings folder", data, 164, false);
        AddPath("Python GUI executable", python, 216, true);
        desktop.Text = "Add desktop shortcut"; desktop.Left = 18; desktop.Top = 273; desktop.Width = 218;
        startup.Text = "Add launch-at-sign-in shortcut"; startup.Left = 250; startup.Top = 273; startup.Width = 285;
        foreach (CheckBox option in new[] {desktop,startup})
        {
            option.BackColor=Brand.Background;
            option.ForeColor=Brand.Text;
            option.UseVisualStyleBackColor=false;
            Controls.Add(option);
        }
        Controls.Add(new Panel { Left=18,Top=309,Width=650,Height=1,BackColor=Brand.Outline });
        Controls.Add(BrandDialog.Label("Start menu shortcut included. Uninstall preserves settings and GitHub sign-in.",
            Brand.Text,18,321,650,25));
        Controls.Add(BrandDialog.Label("Read-only GitHub monitoring. No telemetry. GPLv3 and privacy notices included.",
            Brand.Muted,18,350,650,26));
        var install=BrandDialog.Button("Install / repair / update",18,401,190,true);
        var remove=BrandDialog.Button("Uninstall",220,401,125,false);
        var close=BrandDialog.Button("Close",573,401,95,false);
        install.Click += delegate { Act(false); };
        remove.Click += delegate { Act(true); };
        close.Click += delegate { Close(); };
        Controls.Add(install); Controls.Add(remove); Controls.Add(close);
    }

    private void AddPath(string name, TextBox box, int top, bool file)
    {
        Controls.Add(BrandDialog.Label(name,Brand.Accent,18,top,650,20));
        box.SetBounds(18,top+20,550,25);
        box.BackColor=Brand.Panel;
        box.ForeColor=Brand.Text;
        box.BorderStyle=BorderStyle.FixedSingle;
        Controls.Add(box);
        var browse=BrandDialog.Button("Browse...",580,top+17,88,false);
        browse.Click += delegate
        {
            if (file)
            {
                using (var dialog = new OpenFileDialog { Filter = "Python GUI executable|pythonw.exe", CheckFileExists = true })
                    if (dialog.ShowDialog(this) == DialogResult.OK) box.Text = dialog.FileName;
            }
            else
            {
                using (var dialog = new FolderBrowserDialog { Description = name, ShowNewFolderButton = true })
                {
                    if (Directory.Exists(box.Text)) dialog.SelectedPath = box.Text;
                    if (dialog.ShowDialog(this) == DialogResult.OK) box.Text = dialog.SelectedPath;
                }
            }
        };
        Controls.Add(browse);
    }

    private string Link(Environment.SpecialFolder kind)
    {
        string path = Environment.GetFolderPath(kind);
        if (String.IsNullOrEmpty(path)) throw new IOException("Windows shortcut folder is unavailable.");
        return Path.Combine(path, "Git Monitor.lnk");
    }

    private void Act(bool remove)
    {
        string scratch = null;
        try
        {
            using (Product.Exclusive(Product.MutexName))
            {
                var package = Package.Load();
                var links = new List<string> { Link(Environment.SpecialFolder.Programs) };
                if (remove)
                {
                    if (!BrandDialog.Show(this,"Remove Git Monitor","Remove this installation? Settings and unrelated files will be retained.",true)) return;
                    links.Add(Link(Environment.SpecialFolder.DesktopDirectory));
                    links.Add(Link(Environment.SpecialFolder.Startup));
                    string[] preserved = package.Remove(folder.Text, links);
                    BrandDialog.Show(this,preserved.Length==0?"Git Monitor removed":"Some files retained",
                        preserved.Length==0?"Your settings and GitHub sign-in are unchanged.":String.Join("\n",preserved));
                }
                else
                {
                    if (desktop.Checked) links.Add(Link(Environment.SpecialFolder.DesktopDirectory));
                    if (startup.Checked) links.Add(Link(Environment.SpecialFolder.Startup));
                    string root = Product.Full(folder.Text);
                    string parent = Path.GetDirectoryName(root);
                    Product.NoRedirect(parent);
                    Directory.CreateDirectory(parent);
                    scratch = Path.Combine(parent, ".GitMonitorSetup-" + Guid.NewGuid().ToString("N"));
                    Directory.CreateDirectory(scratch);
                    string receipt = Product.Child(root, Product.Receipt);
                    if (File.Exists(receipt) && !Product.Utf8.GetString(Product.ReadSmall(receipt))
                        .StartsWith(Product.Id + "|" + Product.Version + "|", StringComparison.Ordinal))
                    {
                        // Upgrade the verified old package in place. Existing
                        // runtime paths and shortcut targets are preserved.
                        package.Upgrade(root, scratch);
                    }
                    else package.Install(root, new RuntimeConfig(python.Text, data.Text), links, scratch);
                    BrandDialog.Show(this,"Git Monitor installed","Open it from Start. Keep this Setup executable for repair or uninstall.\n\nGitHub CLI sign-in is managed separately.");
                }
            }
        }
        catch (Exception ex) { BrandDialog.Show(this,"Setup could not complete",ex.Message); }
        finally
        {
            if (scratch != null && Directory.Exists(scratch))
            {
                try { Directory.Delete(scratch, false); }
                catch (IOException) {}
                catch (UnauthorizedAccessException) {}
            }
        }
    }
}
