import sys
import os
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
from src.window_api import WindowAPI
import time
import subprocess

print("Starting backend...")
proc = subprocess.Popen([sys.executable, "-m", "src.backend_server", "5055"])
time.sleep(2)

print("Applying update...")
api = WindowAPI()
api.set_backend_info(proc, 5055)
result = api.apply_live_update(r"Z:\temp\FileDestroyer\update_1.1.16.zip")
print("RESULT:", result)
