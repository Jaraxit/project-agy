// Authenticated desktop PowerShell shim for Project AGY / Nevada.
// Compatible with .NET Framework 4.0 csc.exe (C# 5 syntax only).
// Reads NEVADA_BRIDGE_PORT and NEVADA_BRIDGE_TOKEN from environment, sends
// "<token>\nCWD:<b64_cwd>\n<base64_utf8_script | FILE:b64_path>\n" to
// 127.0.0.1:<port>, writes decoded stdout/stderr in UTF-8, and returns the
// remote exit code.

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
        private const int MaxExitCodeChars = 64;
        private const int MaxOutputB64Chars = 8 * 1024 * 1024;

        private static int Main(string[] args)
        {
            UTF8Encoding utf8 = new UTF8Encoding(false);
            try
            {
                Console.OutputEncoding = utf8;
            }
            catch
            {
                // Ignore when stdout is redirected without a console handle.
            }

            string portStr = Environment.GetEnvironmentVariable("NEVADA_BRIDGE_PORT");
            string token = Environment.GetEnvironmentVariable("NEVADA_BRIDGE_TOKEN");
            string realPs = Environment.GetEnvironmentVariable("NEVADA_REAL_POWERSHELL");
            if (string.IsNullOrEmpty(realPs))
            {
                realPs = DefaultRealPowerShell;
            }

            string mode;
            string payload;
            bool shouldBridge = TryExtractCommand(args, out mode, out payload);

            int port;
            if (!shouldBridge ||
                string.IsNullOrEmpty(portStr) ||
                !int.TryParse(portStr, out port) ||
                port <= 0 || port > 65535 ||
                string.IsNullOrEmpty(token))
            {
                return RunDirect(realPs, args);
            }

            string payloadLine;
            if (mode == "FILE")
            {
                byte[] pathBytes = utf8.GetBytes(payload);
                payloadLine = "FILE:" + Convert.ToBase64String(pathBytes);
            }
            else
            {
                byte[] scriptBytes = utf8.GetBytes(payload);
                if (scriptBytes.Length > MaxScriptBytes)
                {
                    Console.Error.WriteLine("Nevada bridge error: script exceeds limit.");
                    return 1;
                }
                payloadLine = Convert.ToBase64String(scriptBytes);
            }

            string cwd = Environment.CurrentDirectory ?? string.Empty;
            string cwdLine = "CWD:" + Convert.ToBase64String(utf8.GetBytes(cwd));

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
                        writer.WriteLine(cwdLine);
                        writer.WriteLine(payloadLine);
                        writer.Flush();

                        string codeLine = ReadLineBounded(reader, MaxExitCodeChars);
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

                        string stdoutB64 = ReadLineBounded(reader, MaxOutputB64Chars) ?? string.Empty;
                        string stderrB64 = ReadLineBounded(reader, MaxOutputB64Chars) ?? string.Empty;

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

        private static string ReadLineBounded(StreamReader reader, int maxChars)
        {
            StringBuilder sb = new StringBuilder();
            char[] buf = new char[1];
            while (true)
            {
                int n = reader.Read(buf, 0, 1);
                if (n <= 0)
                {
                    if (sb.Length == 0)
                    {
                        return null;
                    }
                    break;
                }
                char c = buf[0];
                if (c == '\n')
                {
                    break;
                }
                if (c == '\r')
                {
                    continue;
                }
                if (sb.Length >= maxChars)
                {
                    throw new IOException("Bridge response line exceeds limit.");
                }
                sb.Append(c);
            }
            return sb.ToString();
        }

        private static bool TryExtractCommand(string[] args, out string mode, out string payload)
        {
            mode = "SCRIPT";
            payload = string.Empty;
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
                    if (args.Length - (i + 1) == 1)
                    {
                        payload = args[i + 1] ?? string.Empty;
                        return payload.Length > 0 && payload != "-";
                    }
                    string rawTail;
                    if (!TryGetRawArgTail(Environment.CommandLine, i + 1, out rawTail))
                    {
                        return false;
                    }
                    payload = rawTail;
                    return payload.Length > 0 && payload != "-";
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
                        payload = Encoding.Unicode.GetString(raw);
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
                    // Fall back to real powershell.exe when script arguments are passed,
                    // preserving $args, named parameters, encoding, and $PSScriptRoot.
                    if (i + 2 < args.Length)
                    {
                        return false;
                    }
                    string path = args[i + 1];
                    if (string.IsNullOrEmpty(path))
                    {
                        return false;
                    }
                    try
                    {
                        FileInfo fi = new FileInfo(path);
                        if (!fi.Exists || fi.Length > MaxScriptBytes)
                        {
                            return false;
                        }
                        mode = "FILE";
                        payload = fi.FullName;
                        return true;
                    }
                    catch
                    {
                        return false;
                    }
                }
            }

            return false;
        }

        // Returns the raw substring of cmdLine immediately following argv[tokenIndex]
        // (tokenIndex 0 is the executable path), preserving quotes for multi-token -Command.
        private static bool TryGetRawArgTail(string cmdLine, int tokenIndex, out string tail)
        {
            tail = string.Empty;
            if (string.IsNullOrEmpty(cmdLine))
            {
                return false;
            }
            int len = cmdLine.Length;
            int pos = 0;
            for (int t = 0; t <= tokenIndex; t++)
            {
                while (pos < len && (cmdLine[pos] == ' ' || cmdLine[pos] == '\t'))
                {
                    pos++;
                }
                if (pos >= len)
                {
                    return false;
                }
                if (t == 0 && cmdLine[pos] == '"')
                {
                    pos++;
                    while (pos < len && cmdLine[pos] != '"')
                    {
                        pos++;
                    }
                    if (pos < len)
                    {
                        pos++;
                    }
                }
                else
                {
                    bool inQuotes = false;
                    while (pos < len)
                    {
                        char c = cmdLine[pos];
                        if (c == '\\')
                        {
                            int bs = 0;
                            while (pos < len && cmdLine[pos] == '\\')
                            {
                                bs++;
                                pos++;
                            }
                            if (pos < len && cmdLine[pos] == '"')
                            {
                                if (bs % 2 == 0)
                                {
                                    inQuotes = !inQuotes;
                                }
                                pos++;
                            }
                            continue;
                        }
                        if (c == '"')
                        {
                            inQuotes = !inQuotes;
                            pos++;
                            continue;
                        }
                        if (!inQuotes && (c == ' ' || c == '\t'))
                        {
                            break;
                        }
                        pos++;
                    }
                }
            }
            while (pos < len && (cmdLine[pos] == ' ' || cmdLine[pos] == '\t'))
            {
                pos++;
            }
            if (pos >= len)
            {
                return false;
            }
            tail = cmdLine.Substring(pos);
            return true;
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
            psi.EnvironmentVariables.Remove("NEVADA_BRIDGE_TOKEN");
            psi.EnvironmentVariables.Remove("NEVADA_BRIDGE_PORT");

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
                if (c == ' ' || c == '\t' || c == '"' || c == '\r' || c == '\n' || c == '\v' || c == '\f')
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
