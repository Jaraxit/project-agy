' Hidden launcher for Project AGYstorm edition (unified codebase --edition agystorm).
Option Explicit
Dim shell, fso, rootDir, localAppData, progFiles, vers, v, candidate, pyw, cmd, i, arg
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
rootDir = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = rootDir
localAppData = shell.ExpandEnvironmentStrings("%LOCALAPPDATA%")
progFiles = shell.ExpandEnvironmentStrings("%ProgramFiles%")
pyw = ""
vers = Array("Python315", "Python314", "Python313", "Python312")
For Each v In vers
    candidate = localAppData & "\Programs\Python\" & v & "\pythonw.exe"
    If fso.FileExists(candidate) Then
        pyw = candidate
        Exit For
    End If
    candidate = progFiles & "\" & v & "\pythonw.exe"
    If fso.FileExists(candidate) Then
        pyw = candidate
        Exit For
    End If
Next
If pyw = "" Then pyw = "pythonw.exe"
cmd = """" & pyw & """ """ & rootDir & "\project_agy.py"" --edition agystorm"
For i = 0 To WScript.Arguments.Count - 1
    arg = Replace(WScript.Arguments(i), """", """""")
    cmd = cmd & " """ & arg & """"
Next
shell.Run cmd, 0, False
