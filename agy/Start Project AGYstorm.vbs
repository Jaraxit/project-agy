' Hidden launcher for Project AGYstorm edition (unified codebase --edition agystorm).
Option Explicit
Dim shell, fso, rootDir, localAppData, vers, v, candidate, pyw, cmd
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
rootDir = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = rootDir
localAppData = shell.ExpandEnvironmentStrings("%LOCALAPPDATA%")
pyw = ""
vers = Array("Python315", "Python314", "Python313", "Python312")
For Each v In vers
    candidate = localAppData & "\Programs\Python\" & v & "\pythonw.exe"
    If fso.FileExists(candidate) Then
        pyw = candidate
        Exit For
    End If
Next
If pyw = "" Then pyw = "pythonw.exe"
cmd = """" & pyw & """ """ & rootDir & "\project_agy.py"" --edition agystorm"
shell.Run cmd, 0, False
