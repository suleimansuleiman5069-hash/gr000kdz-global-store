def test_dump_ruff_fixed_import_blocks():
    paths = (
        "app/core/config.py",
        "app/modules/suppliers/router.py",
        "app/telegram_bot.py",
    )
    for path in paths:
        with open(path, encoding="utf-8") as source:
            lines = source.read().splitlines()
        print(f"\n--- {path} ---")
        print("\n".join(lines[:55]))
    raise RuntimeError("temporary Ruff import-fix inspection")
