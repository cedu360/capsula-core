@echo off
REM ===================================================================
REM  Capsula OS - MODO APRESENTACAO
REM
REM  Sobe o sistema para outras pessoas acessarem, SEM tocar nos seus
REM  dados reais:
REM    - ledger separado em %USERPROFILE%\.capsula-demo
REM    - escuta na rede local (0.0.0.0), nao so' neste PC
REM
REM  Uso:  clique duas vezes neste arquivo
REM  Parar: feche a janela ou Ctrl+C
REM ===================================================================

title Capsula OS - Apresentacao
cd /d "%~dp0"

REM Ledger de demonstracao: o ~/.capsula real fica intocado
set CAPSULA_LEDGER_DIR=%USERPROFILE%\.capsula-demo\ledger
set CAPSULA_LEDGER_MINE_INTERVAL=20
set CAPSULA_LEDGER_MINE_THRESHOLD=3

echo.
echo  ============================================================
echo   CAPSULA OS - MODO APRESENTACAO
echo  ============================================================
echo.
echo   Ledger da demo: %CAPSULA_LEDGER_DIR%
echo   (os seus dados reais em .capsula NAO sao usados)
echo.

REM Descobre o IP desta maquina na rede local
for /f "delims=" %%i in ('powershell -NoProfile -Command "(Get-NetIPAddress -AddressFamily IPv4 ^| Where-Object {$_.InterfaceAlias -notmatch 'Loopback^|WSL^|vEthernet' -and $_.IPAddress -notmatch '^169'} ^| Select-Object -First 1).IPAddress"') do set IPLOCAL=%%i

echo   Neste computador:   http://127.0.0.1:8000
echo   Para os convidados: http://%IPLOCAL%:8000
echo.
echo   ^(os convidados precisam estar no MESMO Wi-Fi^)
echo.
echo  ============================================================
echo.

python -c "import os, sys; sys.path.insert(0, os.getcwd()); import uvicorn; uvicorn.run('capsula.api.main:app', host='0.0.0.0', port=8000)"

pause
