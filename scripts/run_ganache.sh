# Starts a local Ganache blockchain with deterministic accounts so addresses
set -e

PORT=8545
echo "Starting Ganache on http://127.0.0.1:${PORT} (chain id 1337) ..."
npx ganache@7 \
  --deterministic \
  --accounts 10 \
  --defaultBalanceEther 100 \
  --port "${PORT}" \
  --chain.chainId 1337