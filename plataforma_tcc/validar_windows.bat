@echo off
rem Validacao completa da plataforma no Windows. Grava tudo em relatorio_validacao\
rem Nao mexa no mouse/teclado enquanto roda (os testes reais controlam os dois).
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
set REL=relatorio_validacao
if exist "%REL%" rmdir /s /q "%REL%"
mkdir "%REL%"

set PYCMD=
py -3 --version >nul 2>&1 && set "PYCMD=py -3"
if not defined PYCMD ( python --version >nul 2>&1 && set "PYCMD=python" )
if not defined PYCMD (
  echo Python nao encontrado no PATH > "%REL%\00_ERRO.txt"
  echo ERRO > "%REL%\CONCLUIDO.txt"
  exit /b 1
)
%PYCMD% --version > "%REL%\01_versao_python.txt" 2>&1

if not exist ".venv\Scripts\python.exe" %PYCMD% -m venv .venv > "%REL%\02_venv.txt" 2>&1
set VPY=.venv\Scripts\python.exe
if not exist "%VPY%" (
  echo Falha ao criar o ambiente virtual >> "%REL%\00_ERRO.txt"
  echo ERRO > "%REL%\CONCLUIDO.txt"
  exit /b 1
)

"%VPY%" -m pip install -r requirements.txt > "%REL%\03_pip_install.txt" 2>&1
echo pip_install=%errorlevel% > "%REL%\codigos_saida.txt"
if errorlevel 1 (
  echo Falha no pip install >> "%REL%\00_ERRO.txt"
  echo ERRO > "%REL%\CONCLUIDO.txt"
  exit /b 1
)

"%VPY%" scripts\diagnostico_ambiente.py > "%REL%\04_ambiente.txt" 2>&1
echo diagnostico=%errorlevel% >> "%REL%\codigos_saida.txt"

"%VPY%" -m pytest -v -p no:cacheprovider > "%REL%\05_pytest_sem_gui.txt" 2>&1
echo pytest_sem_gui=%errorlevel% >> "%REL%\codigos_saida.txt"

"%VPY%" -m pytest -v -m gui -p no:cacheprovider > "%REL%\06_pytest_gui_real.txt" 2>&1
echo pytest_gui=%errorlevel% >> "%REL%\codigos_saida.txt"

"%VPY%" -m coverage run -m pytest -q -m "gui or not gui" -p no:cacheprovider > "%REL%\07_pytest_para_cobertura.txt" 2>&1
echo coverage_run=%errorlevel% >> "%REL%\codigos_saida.txt"
"%VPY%" -m coverage report > "%REL%\08_cobertura.txt" 2>&1

"%VPY%" scripts\smoke_http.py > "%REL%\09_smoke_http.txt" 2>&1
echo smoke_http=%errorlevel% >> "%REL%\codigos_saida.txt"

"%VPY%" scripts\run_real_experiment.py > "%REL%\10_experimento_real.txt" 2>&1
echo experimento=%errorlevel% >> "%REL%\codigos_saida.txt"
if exist "data\experimento\resumo_experimento.json" copy /y "data\experimento\resumo_experimento.json" "%REL%\" >nul
if exist "data\experimento\execucoes_experimentais.csv" copy /y "data\experimento\execucoes_experimentais.csv" "%REL%\" >nul
if exist "data\experimento\eventos_experimentais.csv" copy /y "data\experimento\eventos_experimentais.csv" "%REL%\" >nul

"%VPY%" scripts\run_real_experiment.py --workflow fluxo_cadastro_portal_web.json --label-prefix portal --data-dir data\experimento_portal > "%REL%\11_experimento_portal.txt" 2>&1
echo experimento_portal=%errorlevel% >> "%REL%\codigos_saida.txt"
if exist "data\experimento_portal\resumo_experimento.json" copy /y "data\experimento_portal\resumo_experimento.json" "%REL%\resumo_portal.json" >nul
if exist "data\experimento_portal\execucoes_experimentais.csv" copy /y "data\experimento_portal\execucoes_experimentais.csv" "%REL%\execucoes_portal.csv" >nul
echo OK > "%REL%\CONCLUIDO.txt"
exit /b 0
