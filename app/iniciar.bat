@echo off
chcp 65001 >nul
cd /d "%~dp0"
title DesDiBot - Trading con disciplina (DEMO/PAPER)
if not exist ".venv\Scripts\python.exe" (
  echo Creando entorno local por primera vez...
  python -m venv .venv
  if errorlevel 1 (
    echo No se pudo crear el entorno. Instala Python 3.12 o superior y vuelve a intentarlo.
    pause
    exit /b 1
  )
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
  if errorlevel 1 (
    echo No se pudieron instalar las dependencias. Comprueba la conexion a internet.
    pause
    exit /b 1
  )
)
".venv\Scripts\python.exe" -B run.py
if errorlevel 1 pause
