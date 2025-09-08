#!/usr/bin/env python
import os
import sys
import dj_database_url
from decouple import config

def main():
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'escala_project.settings')
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)

if __name__ == '__main__':
    main()

DEBUG = False
ALLOWED_HOSTS = ['*']  # depois ajuste para o domínio do Render

DATABASES = {
    'default': dj_database_url.config(default=config('DATABASE_URL'))
}