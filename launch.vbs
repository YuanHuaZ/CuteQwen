' CuteQwen desktop pet - silent launcher
' Prefers the bundled runtime; otherwise probes PATH interpreters with
' `-c "import sys"` so the Microsoft Store placeholder python is skipped.
' Launches detached (Run ..., 0, False) so closing any console leaves it running.
Option Explicit

Dim sh, fso, base, profile, dsh, chosen, cand, cands, i
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

base = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = base
profile = sh.ExpandEnvironmentStrings("%USERPROFILE%")
dsh = profile & "\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\"

chosen = ""
If fso.FileExists(dsh & "pythonw.exe") Then
    chosen = dsh & "pythonw.exe"
ElseIf fso.FileExists(dsh & "python.exe") Then
    chosen = dsh & "python.exe"
End If

If chosen = "" Then
    cands = Array(FindInPath("pythonw.exe"), FindInPath("python.exe"))
    For i = 0 To UBound(cands)
        If chosen = "" Then
            cand = cands(i)
            If cand <> "" Then
                If fso.FileExists(cand) Then
                    If Works(cand) Then chosen = cand
                End If
            End If
        End If
    Next
End If

If chosen = "" Then
    MsgBox "没有找到能正常运行的 Python 3。" & vbCrLf & vbCrLf & _
           "请安装 Python 3.9+ 并勾选 Add python.exe to PATH，" & vbCrLf & _
           "或运行「诊断启动.bat」查看详细报错。", 48, "CuteQwen"
    WScript.Quit 1
End If

sh.Run Chr(34) & chosen & Chr(34) & " -m qwenpet.app", 0, False
WScript.Quit 0

Function Works(exe)
    Dim rc
    On Error Resume Next
    Works = False
    rc = sh.Run(Chr(34) & exe & Chr(34) & " -c " & Chr(34) & "import sys" & Chr(34), 0, True)
    If Err.Number = 0 Then
        If rc = 0 Then Works = True
    End If
    On Error GoTo 0
End Function

Function FindInPath(name)
    Dim p, f
    FindInPath = ""
    p = sh.ExpandEnvironmentStrings("%PATH%")
    For Each f In Split(p, ";")
        If f <> "" Then
            If InStr(LCase(f), "windowsapps") = 0 Then
                If fso.FileExists(f & "\" & name) Then
                    FindInPath = f & "\" & name
                    Exit Function
                End If
            End If
        End If
    Next
End Function
