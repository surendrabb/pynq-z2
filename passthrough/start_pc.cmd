@echo off
REM PC receiver for the Quest passthrough stream (Windows wrapper).
REM Runs win\quest_passthrough_receiver.py with the bench addresses baked in.
setlocal

set ROOT=%~dp0..
set LISTEN=192.168.8.7
set PORT=9100
set OUT=runs\passthrough\frames
set PI_SINK=192.168.1.51:9200
set BENCH_SINK=192.168.1.101:9201

cd /d %ROOT%
python win\quest_passthrough_receiver.py --listen %LISTEN% --port %PORT% ^
    --out %OUT% --save-every 300 --forward %PI_SINK% %BENCH_SINK%
