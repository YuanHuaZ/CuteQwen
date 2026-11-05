# -*- coding: utf-8 -*-
"""生成 Windows 启动脚本。

设计：
  * `启动桌宠.bat`   —— 拉起 `launch.vbs` 后立刻退出，不留控制台
  * `launch.vbs`     —— 优先用 DSH 自带运行时（一定可用），否则在 PATH 里找并
                        用 `-c "import sys"` 实测（避开应用商店的假 python）；
                        最后用 `Run(..., 0, False)` 隐藏窗口、不等待地启动，
                        进程脱离脚本独立存活 —— 关掉任何 cmd 窗口都不会带走桌宠
  * `诊断启动.bat`   —— 出问题时用，带控制台输出
"""

import os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BAT = """@echo off
cd /d "%~dp0"
start "" wscript.exe "%~dp0launch.vbs"
exit /b 0
"""

DIAG = """@echo off
chcp 936 >nul
cd /d "%~dp0"
echo === CuteQwen 诊断启动（带输出，用于排查）===
set PYEXE=
call :try py -3
call :try python
call :try "%USERPROFILE%\\.dsh\\dsh-runtimes\\dsh-primary-runtime\\dependencies\\python\\python.exe"
if not defined PYEXE (
    echo 没有找到可用的 Python 3。
    pause
    exit /b 1
)
echo 使用: %PYEXE%
%PYEXE% -m qwenpet.app
echo.
echo 退出码 %errorlevel%
pause
exit /b 0

:try
if defined PYEXE goto :eof
%~1 %~2 -c "import sys" >nul 2>nul
if not errorlevel 1 set PYEXE=%~1 %~2
goto :eof
"""

VBS = """' CuteQwen desktop pet - silent launcher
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
dsh = profile & "\\.dsh\\dsh-runtimes\\dsh-primary-runtime\\dependencies\\python\\"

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
                If fso.FileExists(f & "\\" & name) Then
                    FindInPath = f & "\\" & name
                    Exit Function
                End If
            End If
        End If
    Next
End Function
"""


def write(name, text):
    p = os.path.join(HERE, name)
    with open(p, "wb") as f:
        f.write(text.replace("\n", "\r\n").encode("gbk"))
    print("wrote", os.path.basename(p), os.path.getsize(p))


def main():
    write("启动桌宠.bat", BAT)
    write("诊断启动.bat", DIAG)
    write("launch.vbs", VBS)


if __name__ == "__main__":
    main()
