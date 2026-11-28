Option Explicit
Dim shell, fs, folder, rc
Set shell = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
folder = fs.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = folder
rc = shell.Run("cmd.exe /d /c ""start_studio.cmd"" /quiet", 0, True)
If rc <> 0 Then
    MsgBox "Unable to start Studio. Install Python 3.8 with Tcl/Tk on Windows 7, then run setup_studio.cmd. See README for details.", 16, "OpenSERVO42C Studio"
End If
