# Software

## `radmap/` — mapping, safety logic and simulator (host side, Python, standard library only)

Turns a stream of `(time, pose, dose-rate reading)` into a dose-rate grid map and decides where the
robot may drive. Design choices that look odd but are deliberate:

| choice | why |
|---|---|
| readings are bound to the pose from `LAG_COMP` seconds earlier | the instrument averages internally (≈ 4 s lag); binding to the current pose smears hot spots forward |
| each cell stores an **upper bound** (Gamma/Poisson quantile + 20 % energy-response term), not a mean | an under-read cell is a safety failure; an over-read cell only costs time |
| saturation / fold-back is detected explicitly | above its range the PDS-GO reading can fall back, so a very hot spot can read as safe |
| keep-out zones are inflated and the robot retreats along its own breadcrumb trail | the only path known to be safe is the one already driven |
| `cps` is never converted to dose rate | the conversion depends on the unknown source spectrum |
| success metric is **false-safe cells** | cells mapped below the safe limit (60 µSv/h) whose true value is ≥ 100 µSv/h |

Main modules: `gridmap.py` (map + upper bounds), `guard.py` (keep-out, retreat), `mission.py`
(lane survey, adaptive dwell), `invert.py` / `gmrf.py` (source localisation, residual field),
`source.py` + `run_sim.py` (simulated detector with lag, noise and saturation), `bench/`
(multi-scenario benchmark), `panel/` (browser control panel), `cmd_sender.py` (signed UDP to MOVE).

```bash
cd software/radmap
python -m unittest discover -s tests -t .      # 236 tests, ≈ 7 min on the author's laptop
python run_sim.py                              # one simulated survey
python bench/run_bench.py                      # full benchmark (slow)
```

`bench/results.md` and `bench/results_bayes.md` are **simulation output** (20 random seeds per
scenario), not field measurements. Comments in this folder are in Chinese.

## `receiver/` — host receiver for SENSE telemetry

`pdsgo_receiver.py` listens for SENSE's HMAC-SHA256-signed UDP lines, rejects bad signatures and
replays, and fans readings out to CSV / stdout / a small web view (`pdsgo/blocks/`). The key is read
from a local file created by `pdsgo/keys.py` with mode 0600; it is not in this repository.
