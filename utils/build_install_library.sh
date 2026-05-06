python3 -m compileall .
python3 -m build
pip install -e /home/rivero/Dropbox/Workspace_Current/Projects/Apps/EcoSim/EcoSimpy_dev/EcoSimpy
python3 -c "import EcoSimpy; print('OK')"
