# This script creates a virtual environment, installs dependencies, and executes the simulation demo.
set -e
cd "$(dirname "$0")/.."

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
source .venv/Scripts/activate
pip install -q -r requirements.txt
python scripts/deploy_and_demo.py