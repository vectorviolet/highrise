# Old saves

Saves written by released versions, loaded by `tests/test_save_fixtures.py`. They are never
regenerated from newer code: they show what players have on disk and in their browser.

| File | Made by | How |
|---|---|---|
| `sqlite_v1.0.0.db` | tag `v1.0.0` | `make_fixture.py v1.0.0` |
| `sqlite_v1.1.0.db` | tag `v1.1.0` | `make_fixture.py v1.1.0` |
| `sqlite_v1.2.0.db` | tag `v1.2.0` | `make_fixture.py v1.2.0` |
| `browser_v1.2.0.json` | tag `v1.2.0`, browser path | `make_fixture.py web` in the `v1.2.0` tree: the page was faked, and the two localStorage stores are kept here by name |
| `schema_base.json` | commit `a766f83` (the mixins, before the save stores) | `make_fixture.py schema` |

`make_fixture.py` booted that version's `Game` with dummy SDL drivers, put a mid-game board on
it (`STATES` in the script) and called its own save methods.

To repeat one, extract the version and its pygamine submodule into an empty folder outside the
repository, then run the script with that folder as the current directory (the old code saves
relative to it) and this repository's Python:

```sh
mkdir -p /tmp/old/src/pygamine
git archive v1.2.0 | tar -x -C /tmp/old
git -C src/pygamine archive "$(git ls-tree v1.2.0 src/pygamine | awk '{print $3}')" | tar -x -C /tmp/old/src/pygamine
repo="$PWD"
(cd /tmp/old && "$repo/.venv/Scripts/python.exe" "$repo/tests/fixtures/saves/make_fixture.py" v1.2.0 out)
```

The last line is for Windows; elsewhere the Python is `.venv/bin/python`.
