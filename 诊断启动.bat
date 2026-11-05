@echo off
chcp 936 >nul
cd /d "%~dp0"
echo === CuteQwen 诊断启动（带输出，用于排查）===
set PYEXE=
call :try py -3
call :try python
call :try "%USERPROFILE%\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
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
