using System;
using System.Diagnostics;
using System.IO;
using System.Linq;

internal static class SteamToNotionLauncher
{
    private static void Pause()
    {
        if (!Console.IsInputRedirected)
        {
            Console.WriteLine("按任意键关闭...");
            Console.ReadKey(true);
        }
    }

    private static string Quote(string value)
    {
        return "\"" + value.Replace("\"", "\\\"") + "\"";
    }

    private static int Main(string[] args)
    {
        var folder = AppDomain.CurrentDomain.BaseDirectory;
        var script = Path.Combine(folder, "main.py");
        if (!File.Exists(script))
        {
            Console.WriteLine("未找到 main.py。请将 SteamToNotion.exe 与 main.py 放在同一文件夹。");
            Pause();
            return 1;
        }

        try
        {
            var startInfo = new ProcessStartInfo
            {
                FileName = "python",
                Arguments = Quote(script) + (args.Length == 0 ? "" : " " + string.Join(" ", args.Select(Quote))),
                WorkingDirectory = folder,
                UseShellExecute = false,
            };
            using (var process = Process.Start(startInfo))
            {
                process.WaitForExit();
                Console.WriteLine();
                Console.WriteLine("程序已结束，退出代码：" + process.ExitCode);
                Pause();
                return process.ExitCode;
            }
        }
        catch (System.ComponentModel.Win32Exception)
        {
            Console.WriteLine("未找到 Python。请先安装 Python，并勾选 Add Python to PATH。");
            Pause();
            return 1;
        }
    }
}
