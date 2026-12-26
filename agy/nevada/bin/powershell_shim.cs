// Authenticated desktop PowerShell shim for Project AGY / Nevada.
// Compatible with .NET Framework 4.0 csc.exe (C# 5 syntax only).
// Reads NEVADA_BRIDGE_PORT and NEVADA_BRIDGE_TOKEN from environment, sends
// "<token>\n<base64_utf8_script>\n" to 127.0.0.1:<port>, writes decoded
// stdout/stderr in UTF-8, and returns the remote exit code.

using System;
using System.Diagnostics;
using System.IO;
using System.Net.Sockets;
using System.Text;

namespace NevadaBridgeShim
{
    internal static class Program
    {
        private const string DefaultRealPowerShell = @"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe";
        private const int MaxScriptBytes = 512 * 1024;

        private static int Main(string[] args)
        {
            string portStr = Environment.GetEnvironmentVariable("NEVADA_BRIDGE_PORT");
            string token = Environment.GetEnvironmentVariable("NEVADA_BRIDGE_TOKEN");
            string realPs = Environment.GetEnvironmentVariable("NEVADA_REAL_POWERSHELL");
            if (string.IsNullOrEmpty(realPs))
            {
                realPs = DefaultRealPowerShell;
            }

            string script;
            bool shouldBridge = TryExtractScript(args, out script);

            int port;
            if (!shouldBridge ||
                string.IsNullOrEmpty(portStr) ||
                !int.TryParse(portStr, out port) ||
                port <= 0 || port > 65535 ||
                string.IsNullOrEmpty(token))
            {
                return RunDirect(realPs, args);
            }

            byte[] scriptBytes = Encoding.UTF8.GetBytes(script);
            if (scriptBytes.Length > MaxScriptBytes)
            {
                Console.Error.WriteLine("Nevada bridge error: script exceeds limit.");
                return 1;
            }

            string b64Script = Convert.ToBase64String(scriptBytes);
            UTF8Encoding utf8 = new UTF8Encoding(false);

            try
            {
                using (TcpClient client = new TcpClient())
                {
                    client.ReceiveTimeout = 75000;
                    client.SendTimeout = 10000;
                    client.Connect("127.0.0.1", port);

                    using (NetworkStream stream = client.GetStream())
                    using (StreamWriter writer = new StreamWriter(stream, utf8, 4096, true))
                    using (StreamReader reader = new StreamReader(stream, utf8, false, 8192, true))
                    {
                        writer.NewLine = "\n";
                        writer.WriteLine(token);
                        writer.WriteLine(b64Script);
                        writer.Flush();

                        string codeLine = reader.ReadLine();
                        if (codeLine == null)
                        {
                            Console.Error.WriteLine("Nevada bridge error: connection closed or rejected.");
                            return 1;
                        }

                        int exitCode;
                        if (!int.TryParse(codeLine.Trim(), out exitCode))
                        {
                            Console.Error.WriteLine("Nevada bridge error: invalid exit code header.");
                            return 1;
                        }

                        string stdoutB64 = reader.ReadLine() ?? string.Empty;
                        string stderrB64 = reader.ReadLine() ?? string.Empty;

                        try
                        {
                            Console.OutputEncoding = utf8;
                        }
                        catch
                        {
                            // Ignore when stdout is redirected without a console handle.
                        }

                        if (stdoutB64.Length > 0)
                        {
                            string outText = utf8.GetString(Convert.FromBase64String(stdoutB64));
                            Console.Out.Write(outText);
                            Console.Out.Flush();
                        }

                        if (stderrB64.Length > 0)
                        {
                            string errText = utf8.GetString(Convert.FromBase64String(stderrB64));
                            Console.Error.Write(errText);
                            Console.Error.Flush();
                        }

                        return exitCode;
                    }
                }
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine("Nevada bridge error: " + ex.Message);
                return 1;
            }
        }

        private static bool TryExtractScript(string[] args, out string script)
        {
            script = string.Empty;
            if (args == null || args.Length == 0)
            {
                return false;
            }

            for (int i = 0; i < args.Length; i++)
            {
                string a = args[i] ?? string.Empty;
                string low = a.ToLowerInvariant();

                if (low == "-command" || low == "-c")
                {
                    if (i + 1 >= args.Length)
                    {
                        return false;
                    }
                    StringBuilder sb = new StringBuilder();
                    for (int j = i + 1; j < args.Length; j++)
                    {
                        if (j > i + 1)
                        {
                            sb.Append(' ');
                        }
                        sb.Append(args[j]);
                    }
                    script = sb.ToString();
                    return script != "-";
                }

                if (low == "-encodedcommand" || low == "-ec" || low == "-enc" || low == "-e")
                {
                    if (i + 1 >= args.Length)
                    {
                        return false;
                    }
                    try
                    {
                        byte[] raw = Convert.FromBase64String(args[i + 1]);
                        script = Encoding.Unicode.GetString(raw);
                        return true;
                    }
                    catch
                    {
                        return false;
                    }
                }

                if (low == "-file" || low == "-f")
                {
                    if (i + 1 >= args.Length)
                    {
                        return false;
                    }
                    string path = args[i + 1];
                    if (File.Exists(path))
                    {
                        script = File.ReadAllText(path, Encoding.UTF8);
                        return true;
                    }
                    return false;
                }
            }

            return false;
        }

        private static int RunDirect(string realPs, string[] args)
        {
            StringBuilder argBuf = new StringBuilder();
            for (int i = 0; i < args.Length; i++)
            {
                if (i > 0)
                {
                    argBuf.Append(' ');
                }
                argBuf.Append(QuoteArg(args[i] ?? string.Empty));
            }

            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = realPs;
            psi.Arguments = argBuf.ToString();
            psi.UseShellExecute = false;

            using (Process p = Process.Start(psi))
            {
                if (p == null)
                {
                    return 1;
                }
                p.WaitForExit();
                return p.ExitCode;
            }
        }

        private static string QuoteArg(string arg)
        {
            if (arg.Length == 0)
            {
                return "\"\"";
            }
            bool needsQuote = false;
            for (int i = 0; i < arg.Length; i++)
            {
                char c = arg[i];
                if (c == ' ' || c == '\t' || c == '"')
                {
                    needsQuote = true;
                    break;
                }
            }
            if (!needsQuote)
            {
                return arg;
            }
            StringBuilder sb = new StringBuilder();
            sb.Append('"');
            int backslashes = 0;
            for (int i = 0; i < arg.Length; i++)
            {
                char c = arg[i];
                if (c == '\\')
                {
                    backslashes++;
                }
                else if (c == '"')
                {
                    sb.Append('\\', backslashes * 2 + 1);
                    sb.Append('"');
                    backslashes = 0;
                }
                else
                {
                    if (backslashes > 0)
                    {
                        sb.Append('\\', backslashes);
                        backslashes = 0;
                    }
                    sb.Append(c);
                }
            }
            if (backslashes > 0)
            {
                sb.Append('\\', backslashes * 2);
            }
            sb.Append('"');
            return sb.ToString();
        }
    }
}
