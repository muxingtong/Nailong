' Windows 桌面宠物 - 静默启动器（双击运行）
' 依次尝试：本机 venv -> 注册表记录 -> 常见安装目录 -> 系统 PATH
Option Explicit

Dim fso, shell, here, pyw, cmd, Q, list, i

Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
here = fso.GetParentFolderName(WScript.ScriptFullName)
Q = Chr(34)

pyw = ""
On Error Resume Next
pyw = shell.RegRead("HKEY_CURRENT_USER\Software\Python\PythonCore\3.13\InstallPath\Executablew")
On Error GoTo 0

list = Array( _
    "C:\Users\14404\AppData\Roaming\xiaoyiwork\users\2d7531d472cce71d\skill-deps\py-venv\Scripts\pythonw.exe", _
    shell.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\Programs\Python\Python313\pythonw.exe", _
    shell.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\Programs\Python\Python312\pythonw.exe", _
    shell.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\Programs\Python\Python311\pythonw.exe", _
    shell.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\Programs\Python\Python310\pythonw.exe", _
    shell.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\Programs\Python\Python39\pythonw.exe", _
    "C:\Python313\pythonw.exe", _
    "C:\Python312\pythonw.exe", _
    "C:\Python311\pythonw.exe" _
)

If pyw <> "" Then
    If Not fso.FileExists(pyw) Then pyw = ""
End If

If pyw = "" Then
    For i = 0 To UBound(list)
        If fso.FileExists(list(i)) Then
            pyw = list(i)
            Exit For
        End If
    Next
End If

If pyw = "" Then pyw = "pythonw.exe"

shell.CurrentDirectory = here
cmd = Q & pyw & Q & " " & Q & here & "\main.py" & Q

On Error Resume Next
shell.Run cmd, 0, False
If Err.Number <> 0 Then
    MsgBox "启动失败：未找到可用的 Python 环境。" & vbCrLf & vbCrLf & _
           "请安装 Python 3.8 以上版本，并执行：" & vbCrLf & _
           "    pip install PyQt5" & vbCrLf & vbCrLf & _
           "然后双击「启动桌宠-调试.bat」可以看到详细报错。", _
           vbCritical, "桌面宠物"
End If
On Error GoTo 0
