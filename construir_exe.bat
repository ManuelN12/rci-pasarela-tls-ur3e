@echo off
rem Construye el ejecutable de Windows (sin instalar nada en el PC donde se use).
rem Doble clic en este fichero. Usa el entorno conda "ur3e" (el mismo del visualizador del UR3e).
rem Resultado: carpeta dist\pasarela_tls_ur3e (y el zip dist\pasarela_tls_ur3e.zip) para llevar en un USB.
rem Solo se usa la biblioteca estandar de Python: en Linux no hace falta ejecutable (python3 lanzador.py).
cd /d "%~dp0"
call "%USERPROFILE%\miniforge3\Scripts\activate.bat" ur3e
if errorlevel 1 (
    echo No se encuentra Miniforge en %USERPROFILE%\miniforge3 o el entorno ur3e.
    pause
    exit /b 1
)

echo.
echo [1/5] Comprobando que Python tiene TLS 1.3 y el visor 3D...
python -c "import ssl,sys; print('   ', sys.version.split()[0], '/', ssl.OPENSSL_VERSION); sys.exit(0 if ssl.HAS_TLSv1_3 else 1)"
if errorlevel 1 (
    echo Este Python no admite TLS 1.3.
    goto error
)
python -c "import pybullet, UR3e_rg2" 2>nul
if errorlevel 1 (
    echo No se encuentra PyBullet o UR3e_rg2 en el entorno ur3e: el visor 3D no estara en el .exe.
    goto error
)

echo [2/5] Instalando PyInstaller en el entorno ur3e...
python -m pip install --quiet pyinstaller
if errorlevel 1 goto error

echo [3/5] Empaquetando (tarda un minuto)...
rem --paths cliente: los modulos del cliente (ur_protocolo, ur_conexion, transporte, visor) estan en cliente\
rem --collect-all: el modelo 3D del UR3e (URDF y mallas) y pybullet_planning, como en el visualizador.
python -m PyInstaller --noconfirm --clean --console --name pasarela_tls_ur3e ^
    --paths cliente ^
    --collect-all UR3e_rg2 --collect-all pybullet_planning ^
    --hidden-import pasarela --hidden-import cliente_seguro ^
    --hidden-import transporte --hidden-import ur_conexion --hidden-import ur_protocolo ^
    --hidden-import visor --hidden-import configuracion ^
    --hidden-import herramientas.robot_falso --hidden-import herramientas.servidor_eco ^
    --hidden-import herramientas.preparar_red ^
    lanzador.py
if errorlevel 1 goto error

echo [4/5] Copiando configuracion y documentacion junto al ejecutable...
xcopy /e /i /y config dist\pasarela_tls_ur3e\config >nul
copy /y README.md dist\pasarela_tls_ur3e\ >nul
if exist docs\GUIA_LABORATORIO.md copy /y docs\GUIA_LABORATORIO.md dist\pasarela_tls_ur3e\ >nul
rem Nunca se copian claves: la PKI no esta en el repositorio (vive en ~/pki).
if exist dist\pasarela_tls_ur3e\*.key (
    echo ERROR: hay una clave privada en la carpeta del ejecutable.
    goto error
)

echo [5/5] Comprimiendo en dist\pasarela_tls_ur3e.zip...
powershell -NoProfile -Command "Compress-Archive -Force -Path dist\pasarela_tls_ur3e -DestinationPath dist\pasarela_tls_ur3e.zip"
if errorlevel 1 goto error

echo.
echo LISTO. Ejecutable: dist\pasarela_tls_ur3e\pasarela_tls_ur3e.exe
echo Doble clic y elegir: 1 pasarela, 2 cliente, 3 robot falso, 4 servidor de eco, 5 preparar red.
echo Para tener varios a la vez, abrir el .exe varias veces (una ventana por programa).
echo Los certificados se buscan en %USERPROFILE%\pki (ver config\*.json).
pause
exit /b 0

:error
echo.
echo ERROR: algo ha fallado. Copia el texto de esta ventana y pegalo en el chat.
pause
exit /b 1
