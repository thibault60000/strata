@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ==========================================
echo    STRATA - Installation
echo ==========================================
set "PY="
for %%v in (3.12 3.13 3.11 3.10 3.14) do (
  if not defined PY (
    py -%%v -c "import sys" >nul 2>&1 && set "PY=py -%%v"
  )
)
if not defined PY (
  python -c "import sys; assert (3,10) <= sys.version_info[:2] <= (3,14)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo.
  echo Python 3.10 to 3.14 was not found on this PC.
  echo Install it first: winget install Python.Python.3.12
  echo.
  pause
  exit /b 1
)
echo Found Python: %PY%
if not exist .venv (
  %PY% -m venv .venv || (echo Failed to create .venv & pause & exit /b 1)
)
if not exist config.json if exist config.example.json copy config.example.json config.json >nul
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt || (echo. & echo Package installation failed. & pause & exit /b 1)
echo.
echo Verifying CAD engine...
.venv\Scripts\python -m engine.check models\support_trofeo_r9.py
echo.
echo Creating STRATA desktop shortcut...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\STRATA.lnk'); $s.TargetPath='%CD%\.venv\Scripts\pythonw.exe'; $s.Arguments='-m engine.app'; $s.WorkingDirectory='%CD%'; $s.IconLocation='%CD%\web\icone.ico'; $s.Description='STRATA - 3D CAD Studio'; $s.Save()"
echo.
echo ==========================================
echo  Installation complete.
echo  Launch STRATA from your Desktop or start.bat
echo ==========================================
pause
