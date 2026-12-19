@echo off
setlocal
pushd "%~dp0"
where cl.exe >nul 2>nul || (echo Open an x64 Native Tools Command Prompt first. & popd & exit /b 1)
cl.exe /nologo /std:c++17 /O2 /EHsc /W4 voice-probe.cpp /link ole32.lib mmdevapi.lib
set "build_result=%errorlevel%"
popd
exit /b %build_result%
