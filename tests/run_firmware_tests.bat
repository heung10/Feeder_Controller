@echo off
setlocal
cd /d "%~dp0.."
call "C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 exit /b 1
if not exist build\tests mkdir build\tests
cl /nologo /std:c++17 /EHsc /Itests tests\firmware_test.cpp /Fobuild\tests\firmware_test.obj /Febuild\tests\firmware_test.exe
if errorlevel 1 exit /b 1
build\tests\firmware_test.exe
