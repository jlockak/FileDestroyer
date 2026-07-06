Install instructions:

MacOS
pyinstaller --name "File Destroyer" --windowed --icon="static/images/icon.icns" --add-data "static/js/tailwind.js:static/js" --add-data "static/js/echarts.min.js:static/js" --add-data "static/images/icon.svg:static/images" airgapped.py

Windows
pyinstaller --noconsole --onefile --icon=app_icon.ico --add-data "static/js/tailwind.js;static/js" --add-data "static/js/echarts.min.js;static/js" --add-data "app_icon.png;." disk_analyzer_airgapped.py