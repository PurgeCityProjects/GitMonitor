using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Text;

namespace PurgeCity.GitMonitor
{
    // Native Windows shell link; its identity matches the monitor window.
    [ComImport, Guid("00021401-0000-0000-C000-000000000046")]
    internal class ShellLinkClass {}
    [ComImport, Guid("000214F9-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface IShellLinkW
    {
        [PreserveSig] int GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder file, int length, IntPtr data, uint flags);
        [PreserveSig] int GetIDList(out IntPtr list);
        [PreserveSig] int SetIDList(IntPtr list);
        [PreserveSig] int GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder text, int length);
        [PreserveSig] int SetDescription([MarshalAs(UnmanagedType.LPWStr)] string text);
        [PreserveSig] int GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder text, int length);
        [PreserveSig] int SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string path);
        [PreserveSig] int GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder text, int length);
        [PreserveSig] int SetArguments([MarshalAs(UnmanagedType.LPWStr)] string text);
        [PreserveSig] int GetHotkey(out short key);
        [PreserveSig] int SetHotkey(short key);
        [PreserveSig] int GetShowCmd(out int show);
        [PreserveSig] int SetShowCmd(int show);
        [PreserveSig] int GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder text, int length, out int index);
        [PreserveSig] int SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string path, int index);
        [PreserveSig] int SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string path, uint reserved);
        [PreserveSig] int Resolve(IntPtr hwnd, uint flags);
        [PreserveSig] int SetPath([MarshalAs(UnmanagedType.LPWStr)] string path);
    }
    [StructLayout(LayoutKind.Sequential)]
    internal struct PropertyKey { public Guid Format; public uint Id; }
    [StructLayout(LayoutKind.Sequential)]
    internal struct PropVariant
    {
        public ushort Type, Reserved1, Reserved2, Reserved3;
        public IntPtr Value, Padding;
    }
    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface IPropertyStore
    {
        [PreserveSig] int GetCount(out uint count);
        [PreserveSig] int GetAt(uint index, out PropertyKey key);
        [PreserveSig] int GetValue(ref PropertyKey key, out PropVariant value);
        [PreserveSig] int SetValue(ref PropertyKey key, ref PropVariant value);
        [PreserveSig] int Commit();
    }

    internal static class Shortcut
    {
        [DllImport("ole32.dll")] private static extern int PropVariantClear(ref PropVariant value);
        private static PropertyKey AppKey()
        { return new PropertyKey { Format = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), Id = 5 }; }
        private static void Check(int result) { if (result < 0) Marshal.ThrowExceptionForHR(result); }

        public static bool Matches(string path, string exe)
        {
            if (!File.Exists(path)) return false;
            Product.NoRedirect(path);
            object obj = new ShellLinkClass();
            try
            {
                ((IPersistFile)obj).Load(path, 0);
                var link = (IShellLinkW)obj;
                var target = new StringBuilder(32768);
                var args = new StringBuilder(32768);
                var icon = new StringBuilder(32768);
                var work = new StringBuilder(32768);
                int iconIndex;
                Check(link.GetPath(target, target.Capacity, IntPtr.Zero, 4));
                Check(link.GetArguments(args, args.Capacity));
                Check(link.GetIconLocation(icon, icon.Capacity, out iconIndex));
                Check(link.GetWorkingDirectory(work, work.Capacity));
                if (!Product.Equal(target.ToString(), exe) || args.Length != 0 ||
                    !Product.Equal(icon.ToString(), exe) || iconIndex != 0 ||
                    !Product.Equal(work.ToString(), Path.GetDirectoryName(exe))) return false;
                var store = (IPropertyStore)obj;
                PropertyKey key = AppKey();
                PropVariant value;
                Check(store.GetValue(ref key, out value));
                try { return value.Type == 31 && Marshal.PtrToStringUni(value.Value) == Product.Id; }
                finally { PropVariantClear(ref value); }
            }
            finally { Marshal.FinalReleaseComObject(obj); }
        }

        public static byte[] CreateBytes(string exe, string tempDirectory)
        {
            string file = Path.Combine(tempDirectory, "link-" + Guid.NewGuid().ToString("N") + ".lnk");
            try
            {
                object obj = new ShellLinkClass();
                try
                {
                    var link = (IShellLinkW)obj;
                    Check(link.SetPath(exe));
                    Check(link.SetArguments(""));
                    Check(link.SetWorkingDirectory(Path.GetDirectoryName(exe)));
                    Check(link.SetDescription("Git Monitor - Purge City Projects"));
                    Check(link.SetIconLocation(exe, 0));
                    var store = (IPropertyStore)obj;
                    var key = AppKey();
                    var value = new PropVariant { Type = 31, Value = Marshal.StringToCoTaskMemUni(Product.Id) };
                    try { Check(store.SetValue(ref key, ref value)); Check(store.Commit()); }
                    finally { Marshal.FreeCoTaskMem(value.Value); }
                    ((IPersistFile)obj).Save(file, true);
                }
                finally { Marshal.FinalReleaseComObject(obj); }
                if (!Matches(file, exe)) throw new IOException("Shortcut identity verification failed.");
                return Product.ReadSmall(file);
            }
            finally { if (File.Exists(file)) File.Delete(file); }
        }
    }
}
