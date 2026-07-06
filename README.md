Wanted something to look for large files on my computer at work

Install instructions:

MacOS
pyinstaller --name "File Destroyer" --windowed --icon="static/images/icon.icns" --add-data "static:static" main.py

Windows
pyinstaller --name "File Destroyer" --noconsole --onefile --icon="static/images/icon.ico" --add-data "static:static" main.py