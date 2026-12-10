@echo off
setlocal
cd /d "%~dp0"

set /p SHOW_NAME="Show name [Taarak Mehta Ka Ooltah Chashmah]: "
if "%SHOW_NAME%"=="" set SHOW_NAME=Taarak Mehta Ka Ooltah Chashmah

set /p CHAR_NAME="Character name [Anjali Mehta(Neha Mehta)]: "
if "%CHAR_NAME%"=="" set CHAR_NAME=Anjali Mehta(Neha Mehta)

set /p START_EP="Start episode [1]: "
if "%START_EP%"=="" set START_EP=1

set /p END_EP="End episode [4850]: "
if "%END_EP%"=="" set END_EP=4850

echo.
echo Scan Speed:
echo   1 = Fast 0.5s (recommended, ~5 min/ep)
echo   2 = Ultra-Fast 1s (~2.5-3 min/ep)
echo   3 = Every Single Frame (slowest)
set /p MODE="Choose [1]: "
if "%MODE%"=="" set MODE=1

set EXTRA_FLAGS=--best-frame-only --stride 12
if "%MODE%"=="2" set EXTRA_FLAGS=--best-frame-only --stride 25
if "%MODE%"=="3" set EXTRA_FLAGS=--stride 1

python -u scripts\colab_drive_worker.py --show "%SHOW_NAME%" --character "%CHAR_NAME%" --start %START_EP% --end %END_EP% %EXTRA_FLAGS%
pause
