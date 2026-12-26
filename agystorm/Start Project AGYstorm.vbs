Set WshShell = CreateObject("WScript.Shell")
Set FSO = CreateObject("Scripting.FileSystemObject")
AppDir = FSO.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = AppDir
Set Env = WshShell.Environment("Process")
Env("PROJECT_AGY_EDITION") = "agystorm"
Env("PROJECT_AGY_THEME") = "agystorm"
Env("PROJECT_AGY_CPU_ONLY") = "1"
Env("PROJECT_AGY_LOW_SPEC") = "1"
Env("PROJECT_AGY_DISABLE_XHIGH") = "1"
WshShell.Run "pythonw.exe """ & AppDir & "\project_agy.py""", 0, False
