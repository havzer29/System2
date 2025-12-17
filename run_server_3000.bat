\
        @echo off
        REM Lance le serveur unifié sur le port 3000
        cd /d "%~dp0"
        echo Démarrage du serveur IA/DC sur le port 3000...
        python unified_system.py --mode server --port 3000
        pause
