@echo off
cd /d "%~dp0escala_project_v1"
call conda activate meu_ambiente
python manage.py runserver
pause
