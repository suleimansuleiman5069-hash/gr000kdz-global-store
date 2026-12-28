def test_dump_ruff_fixed_config_imports():
    with open("app/core/config.py", encoding="utf-8") as source:
        lines = source.read().splitlines()
    print("\n".join(lines[:12]))
    raise RuntimeError("temporary Ruff config import inspection")
