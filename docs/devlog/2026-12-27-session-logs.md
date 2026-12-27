# Session logs and a LOGS button
<!-- index | refs: #136, PR #137 | area: Settings, release -->

**Date:** 2026-12-27 · **Area:** Settings, release · **Issue:** [#136](https://github.com/vectorviolet/highrise/issues/136) · **PR:** [#137](https://github.com/vectorviolet/highrise/pull/137)

## Context

A downloaded build has no console, so a crash or a bug on a play-tester's computer left nothing
behind. The owner asked for logs in every game. pygamine 2.1.0 has the module (its ADR 0015):
one file per session, the newest 10 kept, a message box after a crash and a notice on the next start.

## Options

For where the button goes on the full Settings page:

<table>
<tr>
<td><img src="img/136-settings-logs.png" width="400"><br>A: a fourth button in the same stack, the panel 80 px taller (chosen).</td>
<td><img src="img/136-settings-web-android.png" width="400"><br>Without a logs folder (browser, Android): the panel keeps its old size.</td>
</tr>
</table>

Shrinking the spacing to keep the old panel size, or a small button outside the stack, would both
have broken the menu style; neither was mocked up.

## Decision

The owner asked for the logs, a folder button in Settings and something shown after a crash, and
left the details to Claude. Default chosen by Claude:

- LOGS is the fourth button, blue like the buttons above it, over GO BACK. Where there is no
  folder to open it is hidden and GO BACK moves up.
- `__main__.py` starts the log before the game is built and runs through `logs.run_guarded`. The web
  entry starts it too but keeps its own error panel, without `run_guarded`.
- The game logs the loaded save, New Game, opening and leaving the board, NEXT AGE and saved
  settings. Highrise has no runs or score, so the board line carries age, size, buildings, highest
  level and money. The browser's timed autosaves are not logged.

## Result

<img src="img/136-settings-logs-tr.png" width="640">

Known issue: closing the window during the intro skips the log's "session ended" line, so the next
start shows the crash notice once although nothing crashed
([pygamine#135](https://github.com/vectorviolet/pygamine/issues/135), to be fixed in the engine).

## Revisit if

- A bug report needs more than these lines to reproduce.
