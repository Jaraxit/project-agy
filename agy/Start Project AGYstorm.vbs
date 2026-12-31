' Hidden launcher for Project AGYstorm edition (unified codebase --edition agystorm).
Option Explicit
Dim shell, fso, rootDir, localAppData, progFiles, vers, v, candidate, pyw, cmd, i, arg
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
rootDir = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = rootDir
localAppData = shell.ExpandEnvironmentStrings("%LOCALAPPDATA%")
progFiles = shell.ExpandEnvironmentStrings("%ProgramFiles%")
pyw = rootDir & "\.venv\Scripts\pythonw.exe"
If Not fso.FileExists(pyw) Then
    If fso.FolderExists(rootDir & "\.venv") Or fso.FileExists(rootDir & "\.agy-venv") Then
        MsgBox "Project AGY virtual environment is missing or incomplete. Run Setup to repair it.", 16, "Project AGY"
        WScript.Quit 1
    End If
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
End If
If pyw = "" Then pyw = "pythonw.exe"
cmd = """" & pyw & """ """ & rootDir & "\project_agy.py"" --edition agystorm"
For i = 0 To WScript.Arguments.Count - 1
    arg = Replace(WScript.Arguments(i), """", """""")
    cmd = cmd & " """ & arg & """"
Next
shell.Run cmd, 0, False
