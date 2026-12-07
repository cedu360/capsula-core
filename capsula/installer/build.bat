@echo off
REM ============================================================
REM build.bat — Compila capsula-node.exe + prepara instalador
REM Executar na RAIZ do projeto (pasta que contém capsula-node.py)
REM ============================================================

setlocal EnableDelayedExpansion

echo.
echo ============================================================
echo   Capsula No — Build Script
echo ============================================================
echo.

REM ── Verifica Python ──────────────────────────────────────────
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERRO] Python nao encontrado no PATH.
    echo        Instale Python 3.10+ de https://python.org e marque "Add to PATH".
    pause
    exit /b 1
)

for /f "tokens=2" %%v in ('python --version 2^>^&1') do set PY_VER=%%v
echo [OK] Python %PY_VER% encontrado.

REM ── Instala / atualiza PyInstaller ───────────────────────────
echo.
echo [1/4] Instalando PyInstaller...
pip install --upgrade pyinstaller >nul 2>&1
if errorlevel 1 (
    echo [ERRO] Falha ao instalar PyInstaller.
    pause
    exit /b 1
)
echo [OK] PyInstaller pronto.

REM ── Instala dependencias do projeto ──────────────────────────
echo.
echo [2/4] Instalando dependencias do projeto...
pip install -r requirements.txt >nul 2>&1
if errorlevel 1 (
    echo [AVISO] Algumas dependencias podem ter falhado. Continuando...
)
echo [OK] Dependencias instaladas.

REM ── Verifica nssm.exe ─────────────────────────────────────────
echo.
echo [3/4] Verificando nssm.exe...
if not exist "installer\nssm.exe" (
    echo [AVISO] installer\nssm.exe nao encontrado!
    echo.
    echo  ^> Baixe nssm 2.24 em: https://nssm.cc/release/nssm-2.24.zip
    echo  ^> Extraia nssm-2.24\win64\nssm.exe para a pasta installer\
    echo.
    echo  O build do .exe continuara, mas o instalador final (.iss) nao funcionara
    echo  sem o nssm.exe. Copie-o antes de compilar o setup.iss no Inno Setup.
    echo.
    pause
) else (
    echo [OK] nssm.exe encontrado.
)

REM ── Compila com PyInstaller ───────────────────────────────────
echo.
echo [4/4] Compilando capsula-node.exe com PyInstaller...
echo       (isso pode levar 1-3 minutos na primeira vez)
echo.

pyinstaller installer\capsula-node.spec --noconfirm

if errorlevel 1 (
    echo.
    echo [ERRO] PyInstaller falhou. Veja o log acima para detalhes.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   Build concluido com sucesso!
echo ============================================================
echo.
echo   Executavel gerado: dist\capsula-node.exe
echo.
echo   Proximos passos para gerar o instalador:
echo   1. Certifique-se de que installer\nssm.exe esta presente
echo   2. Abra installer\setup.iss no Inno Setup Compiler
echo   3. Menu: Build ^> Compile  (ou pressione Ctrl+F9)
echo   4. O instalador final sera gerado em dist\installer\
echo.

pause
endlocal
