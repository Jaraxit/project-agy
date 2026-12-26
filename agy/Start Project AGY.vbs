' Hidden launcher for Project AGY (WindowStyle 0, portable across Windows users).
' Uses pythonw.exe directly so data\runtime.json records the exact daemon PID.
Option Explicit

Dim shell, fso, rootDir, localAppData, vers, v, candidate, pyw, scriptPath, extraArgs, i, cmd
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
If pyw = "" Then
    pyw = "pythonw.exe"
End If

scriptPath = rootDir & "\project_agy.py"
extraArgs = ""
For i = 0 To WScript.Arguments.Count - 1
    extraArgs = extraArgs & " """ & WScript.Arguments(i) & """"
Next

cmd = """" & pyw & """ """ & scriptPath & """" & extraArgs
shell.Run cmd, 0, False
