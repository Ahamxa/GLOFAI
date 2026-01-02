# check_setup.py
import os
import sys
import importlib.util

print("--- GLOFAI DIAGNOSTICS ---")
print(f"Current Working Directory: {os.getcwd()}")

# 1. Check Folder Structure
expected_path = os.path.join("glofai", "satellite")
if os.path.exists(expected_path):
    print(f"✔ Folder found: {expected_path}")
else:
    print(f"❌ ERROR: Folder missing: {expected_path}")
    print(f"   You likely put 'satellite' in the main folder.")
    print(f"   MOVE IT TO: {os.path.join(os.getcwd(), 'glofai', 'satellite')}")

# 2. Check Files
required = ["__init__.py", "lakes.py", "ndwi.py", "folium_layers.py"]
missing = []
for f in required:
    fpath = os.path.join(expected_path, f)
    if os.path.exists(fpath):
        print(f"✔ File found: {f}")
    else:
        print(f"❌ File missing: {f}")
        missing.append(f)

if missing:
    print("--- STOPPING: Fix missing files first ---")
    sys.exit(1)

# 3. Check Import Logic
print("\n--- ATTEMPTING IMPORT ---")
try:
    import glofai.satellite.lakes
    print("✔ Success! Python can see the module.")
except ImportError as e:
    print(f"❌ Import Failed: {e}")
    print("   Make sure 'glofai' folder has an __init__.py file too.")

print("\n--- DONE ---")