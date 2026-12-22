using System;
using System.Drawing;
using System.Windows.Forms;

namespace PurgeCity.GitMonitor
{
    internal static class BrandDialog
    {
        public static Button Button(string text, int left, int top, int width, bool primary)
        {
            var button = new Button { Text=text, Left=left, Top=top, Width=width, Height=32,
                FlatStyle=FlatStyle.Flat, UseVisualStyleBackColor=false,
                BackColor=primary ? Brand.Selection : Brand.Panel, ForeColor=Brand.Text };
            button.FlatAppearance.BorderColor = Brand.Outline;
            button.FlatAppearance.MouseOverBackColor = Brand.Hover;
            button.FlatAppearance.MouseDownBackColor = Brand.Pressed;
            return button;
        }

        public static Label Label(string text, Color color, int x, int y, int w, int h)
        {
            return new Label { Text=text, Left=x, Top=y, Width=w, Height=h,
                ForeColor=color, BackColor=Brand.Background };
        }

        public static bool Show(IWin32Window parent, string title, string message, bool confirm=false)
        {
            using (var window = new Form { Text=title+" | Purge City Projects",
                BackColor=Brand.Background, ForeColor=Brand.Text, Font=new Font("Segoe UI",10),
                ClientSize=new Size(490,246), FormBorderStyle=FormBorderStyle.FixedDialog,
                StartPosition=parent==null ? FormStartPosition.CenterScreen : FormStartPosition.CenterParent,
                ShowInTaskbar=parent==null, MinimizeBox=false, MaximizeBox=false })
            {
                window.Controls.Add(new Panel { Dock=DockStyle.Top, Height=3, BackColor=Brand.Outline });
                window.Controls.Add(Label("PURGE CITY PROJECTS",Brand.Outline,18,12,454,22));
                var heading=Label(title,Brand.Accent,18,36,454,32);
                heading.Font=new Font("Segoe UI",14,FontStyle.Bold);
                window.Controls.Add(heading);
                var detail=new TextBox { Text=message.Replace("\r\n","\n").Replace("\n",Environment.NewLine),
                    Multiline=true,ReadOnly=true,ScrollBars=ScrollBars.Vertical,
                    Left=18,Top=75,Width=454,Height=111,BackColor=Brand.Panel,
                    ForeColor=Brand.Text,BorderStyle=BorderStyle.FixedSingle };
                window.Controls.Add(detail);
                var ok=Button(confirm?"Uninstall":"OK",352,200,120,true);
                ok.DialogResult=DialogResult.OK;
                window.Controls.Add(ok);
                if(confirm)
                {
                    var cancel=Button("Cancel",224,200,120,false);
                    cancel.DialogResult=DialogResult.Cancel;
                    window.Controls.Add(cancel);
                    window.AcceptButton=cancel;
                    window.CancelButton=cancel;
                }
                else { window.AcceptButton=ok;window.CancelButton=ok; }
                return (parent==null ? window.ShowDialog() : window.ShowDialog(parent))==DialogResult.OK;
            }
        }
    }
}
