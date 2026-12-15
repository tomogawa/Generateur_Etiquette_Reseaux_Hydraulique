@echo off
REM Construit dist\EtiquetteGenerator.exe (un seul fichier, autonome)
cd /d "%~dp0"
python -m pip install --upgrade -r requirements.txt pyinstaller || goto :erreur
python -m pytest -q || goto :erreur
pyinstaller EtiquetteGenerator.spec --noconfirm --clean || goto :erreur
echo.
echo OK : dist\EtiquetteGenerator.exe
pause
exit /b 0
:erreur
echo.
echo ECHEC de la construction.
pause
exit /b 1
