"""Grades the programs handed in after each change. usage: python3 tools/grade.py haiku/aye-1"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from score import hidden

folder = pathlib.Path(sys.argv[1])
lang = "aye" if folder.name.startswith("aye") else "ts"
for k in range(1, 1 + len(list(folder.glob("stage*")))):
    res, bad = hidden(lang, (folder / f"stage{k}").resolve(), k)
    print(f"stage {k}: {res[0]} of {res[1]} hidden scenarios passed" if res else f"stage {k}: {bad}")
