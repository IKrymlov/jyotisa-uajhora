"""Запускач машини станів цієї бази: команди — `python state.py -h`; рушій спільний (screening/state/engine)."""
import pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for p in (HERE / 'engine', HERE.parents[1] / 'state' / 'engine') if (p / 'engine.py').is_file())))
import engine

engine.main(HERE)
