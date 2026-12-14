"""Spec 148: the logic of the five state readers, one module per script: triage_state.py's in
triage.py, and watch.py, intake.py, setup.py and upstream.py likewise. The file at a script's path
keeps only the guard and a shim (skills/_shipmill_guard.py) that hands its readers this package's
module"""
