@echo off
cd /d "%~dp0"
where pythonw >nul 2>nul && (start "" pythonw gerador_etiquetas.py) || (start "" "%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe" gerador_etiquetas.py)
