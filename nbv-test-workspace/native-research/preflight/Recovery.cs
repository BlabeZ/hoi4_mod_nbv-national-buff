// Self-contained: no dependency on Entry.exe, NBVUpdate.exe, the feed or Steam APIs.
using System;
using System.IO;
#if CANDIDATE
using System.Windows.Forms;
#endif

internal static class Recovery
{
    private static string Restore(bool uninstall)
    {
        Lab.SetPaused(true);
#if CANDIDATE
        Registration.Disable();
#endif
        Lab.CheckPending();
        if (LaunchGuard.Official()) return "already-original";
#if CANDIDATE
        // Uninstall may undo our original installation over a known, same-
        // build achievement edition. --restore remains strictly retail.
        if (uninstall && Lab.AlternateInUse()) return "already-initial";
        if (uninstall && Lab.OnlyInitial(Lab.CheckManaged())) return Lab.RestoreInitial();
#endif
        return Lab.RestoreOriginal();
    }

    // Never delete directories or arbitrary "old versions". A replaced binary
    // may belong to a concurrent install. Preserve it and the recovery material.
    private static void RemoveOwned(string file, string pin)
    {
        if (!File.Exists(file)) return;
        Lab.Plain(file);
        Entry.Need(Entry.FileHash(file) == pin, "changed-tool");
        string held = file + "." + Guid.NewGuid().ToString("N") + ".removing";
        File.Move(file, held);
        try
        {
            Lab.Plain(held);
            Entry.Need(Entry.FileHash(held) == pin, "changed-tool");
            File.Delete(held);
        }
        catch
        {
            if (!File.Exists(file) && File.Exists(held)) File.Move(held, file);
            throw;
        }
    }

    private static string Act(string action)
    {
        // Detach first, even if the worker has crashed or holds the write lock.
        if (action == "--detach" || action == "--uninstall")
        {
            SteamOptions.Detach(Pins.Config, LaunchGuard.Start);
            Entry.Need(!SteamOptions.Attached(Pins.Config, LaunchGuard.Start), "still-attached");
            if (action == "--detach")
            {
#if CANDIDATE
                try
                {
                    Lab.Idle();
                    using (Lab.Lock()) Registration.Disable();
                }
                catch (Exception) { return "detached-check-mods"; }
#endif
                return "detached";
            }
        }
        using (Lab.Lock())
        {
            switch (action)
            {
#if CANDIDATE
                case "--install": return Registration.Install();
                case "--restore-initial":
                    Lab.Idle();
                    Lab.CheckPending();
                    return Lab.RestoreInitial(disable:true);
#endif
                case "--pause": Lab.SetPaused(true); return "paused";
                case "--resume": Lab.CheckPending(); Lab.SetPaused(false); return "resumed";
                case "--restore": Lab.Idle(); return Restore(false);
                case "--uninstall":
                    Lab.Idle();
                    Restore(true);
#if CANDIDATE
                    Entry.Need(LaunchGuard.Official() || Lab.AlternateInUse(), "unverified-program");
#else
                    Entry.Need(LaunchGuard.Official(), "unverified-program");
#endif
                    Entry.Need(!SteamOptions.Attached(Pins.Config, LaunchGuard.Start), "still-attached");
#if CANDIDATE
                    Registration.Unregister();
#endif
                    RemoveOwned(LaunchGuard.Worker, Pins.Worker);
                    RemoveOwned(LaunchGuard.Start, Pins.Start);
                    return "uninstalled";
                default: throw new InvalidDataException("wrong-action");
            }
        }
    }

#if CANDIDATE
    private static void Menu()
    {
        Application.EnableVisualStyles();
        using (var form = new Form { Text = "国家修正统计 · 独立恢复", Width = 530, Height = 430,
                FormBorderStyle = FormBorderStyle.FixedDialog, MaximizeBox = false,
                StartPosition = FormStartPosition.CenterScreen })
        {
            form.Controls.Add(new Label { Left = 18, Top = 16, Width = 488, Height = 52,
                Text = "在 Paradox 启动器关闭“国家修正统计”可停用界面和成就规则。\n" +
                       "这不会还原程序或暂停更新。要撤回 Steam 入口，请先完全退出 Steam。" });
            string[,] choices = {
                {"暂停自动更新", "--pause", "当前游戏程序保持不变。"},
                {"恢复自动更新", "--resume", "下次从本工具启动时再检查更新。"},
                {"还原官方程序", "--restore", "只使用同版备份，并暂停更新。"},
                {"还原安装前程序", "--restore-initial", "还原同一构建的首次备份，可能是第三方成就版。暂停更新。"},
                {"撤回 Steam 入口", "--detach", "移除本工具的启动设置并停用托管界面，保留其他参数。"},
                {"卸载更新工具", "--uninstall", "撤回入口，优先还原同版官方程序，缺少时可还原首次成就版。保留备份。"}
            };
            for (int i = 0; i < choices.GetLength(0); i++)
            {
                string label = choices[i,0], action = choices[i,1], detail = choices[i,2];
                var button = new Button { Text = label, Left = 18, Top = 68 + i*43, Width = 135, Height = 34 };
                button.Click += delegate {
                    if (MessageBox.Show(detail + "\n确定要" + label + "吗？", label,
                            MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK) return;
                    try {
                        string result = Act(action);
                        MessageBox.Show(result == "detached-check-mods" ?
                            "Steam 入口已撤回。未能确认外置内容已停用，请在启动器中关闭“国家修正统计”。" :
                            "已完成。" + detail, label);
                    } catch (Exception e) { LaunchGuard.Error(e.Message); }
                };
                form.Controls.Add(button);
                form.Controls.Add(new Label { Text = detail, Left = 166, Top = 72 + i*43,
                                              Width = 337, Height = 34 });
            }
            form.Controls.Add(new Label { Left = 18, Top = 337, Width = 485, Height = 42,
                Text = "保留本恢复工具、备份和记录。不修改播放集、其他模组或存档。\n" +
                       "如程序来源无法确认，请撤回入口后通过 Steam 校验游戏文件。" });
            Application.Run(form);
        }
    }
#endif

    internal static int Run(string[] args)
    {
#if CANDIDATE
        if (args.Length == 0) { Menu(); return 0; }
#endif
        Entry.Need(args.Length == 1, "wrong-action");
        Console.WriteLine(Act(args[0]));
        return 0;
    }
}
