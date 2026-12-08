' =========================================================================
' AutoCVAT Silent Server Launcher (Windows Background)
' Chay an Server AutoCVAT ma khong lam xuat hien cua so den Command Prompt (WindowStyle = 0)
' =========================================================================
Set WshShell = CreateObject("WScript.Shell")
Set Fso = CreateObject("Scripting.FileSystemObject")
strPath = Fso.GetParentFolderName(Fso.GetParentFolderName(Fso.GetParentFolderName(WScript.ScriptFullName)))
WshShell.CurrentDirectory = strPath
batFile = Chr(34) & strPath & "\Start_AutoCVAT_Server.bat" & Chr(34)
WshShell.Run batFile, 0, False
