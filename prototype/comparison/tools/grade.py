"""Grades the programs handed in after each change. usage: python3 tools/grade.py pilots/aye"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from score import hidden

folder = pathlib.Path(sys.argv[1])
for k in range(1, 7):
    p = next(folder.glob(f"stage{k}.*"))
    res, bad = hidden(p.suffix[1:], p.resolve(), k)
    print(f"stage {k}: {res[0]} of {res[1]} hidden scenarios passed" if res else f"stage {k}: {bad}")
