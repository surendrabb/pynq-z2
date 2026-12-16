@echo off
REM Wired ADC path: Quest -> USB (adb reverse) -> this PC -> bench Ethernet.
REM Start order is enforced here: receiver first, then the tunnel supervisor.
REM Stop everything with passthrough\stop_all.cmd (or Ctrl-C the windows).
setlocal
cd /d "%~dp0.."

set PORT=9100
set PI=192.168.1.51:9200
set BOARD=192.168.1.101:9201

echo Starting USB receiver on 127.0.0.1:%PORT%
start "quest-rx" cmd /c python win\quest_passthrough_receiver.py --transport tcp --listen 127.0.0.1 --port %PORT% --forward %PI% %BOARD%

timeout /t 2 >nul

echo Arming tunnel and launching the app
start "quest-usb" cmd /c python win\quest_usb_link.py --port %PORT%

echo.
echo Receiver keeps runs\passthrough\frames\latest.jpg current; the supervisor
echo re-arms adb reverse and relaunches the app if the stream stalls.
echo Close both windows to stop, or run passthrough\stop_all.cmd.
endlocal
