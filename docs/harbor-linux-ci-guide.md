# Running Live Harbor v0.25.x Validation (Linux / WSL2 / CI)

This host uses Windows with **Python 3.10.0**, no Docker daemon, and no Harbor CLI.
Harbor `0.25.*` requires **Python ≥3.12** and **Docker**.

## 1. Prerequisites on Ubuntu / WSL2
```bash
sudo apt-get update && sudo apt-get install -y git docker.io python3.12 python3.12-venv
python3.12 -m venv ~/.harbor-venv
source ~/.harbor-venv/bin/activate
pip install "harbor>=0.25.0,<0.26.0"
harbor --version
```

## 2. Extract Exported BYTEFORGE Harbor Bundle
```bash
unzip click-harbor-packages.zip -d ./harbor-tasks
```

## 3. Execute NOP (`reward = 0.0`) & Oracle (`reward = 1.0`) Agents
For each extracted `<task-slug>/` directory:
```bash
harbor run -p "./harbor-tasks/<task-slug>" -a nop    -k 1 -o "./harbor-logs/<task-slug>-nop"    --no-delete -y
harbor run -p "./harbor-tasks/<task-slug>" -a oracle -k 1 -o "./harbor-logs/<task-slug>-oracle" --no-delete -y
```

Expected verified verifier outputs:
- **`nop` agent:** `/logs/verifier/reward.txt` -> `0.0` (generated `fail_to_pass` tests fail on unmodified baseline).
- **`oracle` agent:** `/logs/verifier/reward.txt` -> `1.0` (`solution/solve.sh` applies cleanly and all `fail_to_pass` + `pass_to_pass` tests pass).
