# -*- mode: python ; coding: utf-8 -*-
# Construction : build_exe.bat   (ou : pyinstaller EtiquetteGenerator.spec --noconfirm)
#
# Toutes les ressources (pictos, police, catalogue, référentiels) sont embarquées
# dans l'exe : plus besoin de copier des dossiers à côté, ni de LaTeX/tectonic.

a = Analysis(
    ['EtiquetteGenerator.pyw'],
    pathex=['.'],
    binaries=[],
    datas=[
        ('etiquettes/assets', 'etiquettes/assets'),
        ('etiquettes/data', 'etiquettes/data'),
    ],
    hiddenimports=['PIL._tkinter_finder', 'reportlab.graphics.barcode', 'segno', 'win32print', 'win32gui', 'PIL.ImageWin'],
    hookspath=[],
    runtime_hooks=[],
    excludes=['numpy', 'matplotlib', 'scipy', 'pandas', 'IPython', 'pytest'],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='EtiquetteGenerator',
    icon='etiquettes/assets/icone.ico',
    debug=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
)
