#!/usr/bin/env bash
set -Eeuo pipefail
: "${GENERATE_MAX_CONFIGS:=false}"
cd "$PIPELINE_DIR"

if [[ "$GENERATE_MAX_CONFIGS" == "true" ]]; then
  echo "MAX mode enabled for this manual run."
  GH_TOKEN="$GH_TOKEN" python src/fetch_configs.py --maximum-power
else
  echo "Standard mode enabled; MAX generation is disabled."
  GH_TOKEN="$GH_TOKEN" python src/fetch_configs.py
fi
unset GH_TOKEN
test -s configs/proxy_configs.txt || {
  echo "Fetch stage produced no fresh proxy_configs.txt; refusing to publish." >&2
  exit 1
}
python - <<'PY'
from pathlib import Path
p = Path('configs/proxy_configs.txt')
entries = [line.strip() for line in p.read_text(encoding='utf-8').splitlines()
           if line.strip() and not line.lstrip().startswith('//') and not line.lstrip().startswith('#')]
if not entries:
    raise SystemExit('Fetcher produced a header-only file; refusing to publish.')
print(f'Fetcher produced {len(entries)} candidate lines.')
PY
test -s configs/channel_stats.json || {
  echo "Fetch stage did not produce fresh channel statistics." >&2
  exit 1
}
python -m json.tool configs/channel_stats.json > /dev/null

python src/enrich_configs.py configs/proxy_configs.txt configs/location_cache.json
python src/rename_configs.py configs/location_cache.json configs/proxy_configs.txt configs/proxy_configs.txt
test -s configs/proxy_configs.txt || {
  echo "Enrichment/rename stage produced an empty input." >&2
  exit 1
}

if [[ "$GENERATE_MAX_CONFIGS" == "true" ]]; then
  python src/xray_config_tester.py configs/proxy_configs.txt configs/proxy_configs_max.txt 2>&1 | tee xray-test.log
  if grep -Fq "No working configs found" xray-test.log; then
    echo "Xray tester found no working configs; refusing to publish fallback input." >&2
    exit 1
  fi
  test -s configs/proxy_configs_max.txt || {
    echo "Xray maximum-mode test stage produced no tested configs." >&2
    exit 1
  }
  python src/dual_config_outputs.py split-xray --input configs/proxy_configs.txt --maximum configs/proxy_configs_max.txt --standard configs/proxy_configs_tested.txt --limit 666
else
  python src/xray_config_tester.py configs/proxy_configs.txt configs/proxy_configs_tested.txt 2>&1 | tee xray-test.log
  if grep -Fq "No working configs found" xray-test.log; then
    echo "Xray tester found no working configs; refusing to publish fallback input." >&2
    exit 1
  fi
  test -s configs/proxy_configs_tested.txt || {
    echo "Xray standard test stage produced no tested configs." >&2
    exit 1
  }
fi
cp configs/proxy_configs_tested.txt configs/proxy_configs.txt

python src/country_splitter.py configs/proxy_configs_tested.txt configs/location_cache.json configs/location

python src/config_to_singbox.py configs/proxy_configs_tested.txt configs/singbox_configs_all.json
test -s configs/singbox_configs_all.json
python -m json.tool configs/singbox_configs_all.json > /dev/null

if [[ "$GENERATE_MAX_CONFIGS" == "true" ]]; then
  python src/config_to_singbox.py configs/proxy_configs_max.txt configs/singbox_configs_max_all.json
  test -s configs/singbox_configs_max_all.json
  python -m json.tool configs/singbox_configs_max_all.json > /dev/null

  python src/config_tester.py configs/singbox_configs_max_all.json configs/singbox_configs_max.json 2>&1 | tee singbox-test.log
  if grep -Fq "No working configs found" singbox-test.log; then
    echo "sing-box tester found no working configs; refusing to publish fallback input." >&2
    exit 1
  fi
  test -s configs/singbox_configs_max.json || {
    echo "sing-box maximum-mode test stage produced no tested configs." >&2
    exit 1
  }
  python - <<'PY'
import json
from pathlib import Path
p = Path('configs/singbox_configs_max.json')
data = json.loads(p.read_text(encoding='utf-8'))
outbounds = data.get('outbounds') if isinstance(data, dict) else None
if not isinstance(outbounds, list):
    raise SystemExit('sing-box maximum output has no outbounds list')
excluded = {'selector', 'urltest', 'direct', 'block', 'dns'}
proxies = [item for item in outbounds if isinstance(item, dict) and item.get('type') not in excluded]
if not proxies:
    raise SystemExit('sing-box maximum output contains no tested proxy outbounds')
print(f'Validated {len(proxies)} maximum sing-box proxy outbounds.')
PY
  python src/dual_config_outputs.py subset-singbox --maximum-tested configs/singbox_configs_max.json --standard-source configs/singbox_configs_all.json --standard-output configs/singbox_configs_tested.json
  python src/xray_balancer.py configs/proxy_configs_max.txt configs/xray_loadbalanced_config_max.json
else
  python src/config_tester.py configs/singbox_configs_all.json configs/singbox_configs_tested.json 2>&1 | tee singbox-test.log
  if grep -Fq "No working configs found" singbox-test.log; then
    echo "sing-box tester found no working configs; refusing to publish fallback input." >&2
    exit 1
  fi
  test -s configs/singbox_configs_tested.json || {
    echo "sing-box standard test stage produced no tested configs." >&2
    exit 1
  }
fi
cp configs/singbox_configs_tested.json configs/singbox_configs_all.json

python src/country_selector.py configs/proxy_configs_tested.txt configs/location_cache.json configs/singbox_configs_tested.json configs/country.txt

python src/security_filter.py
python src/singbox_to_clash.py
python src/xray_balancer.py
python src/xray_fragment_balancer.py

# Required generated outputs must be fresh and structurally valid.
required_files=(
  configs/proxy_configs.txt
  configs/proxy_configs_tested.txt
  configs/country.txt
  configs/location_cache.json
  configs/singbox_configs_all.json
  configs/singbox_configs_tested.json
  configs/singbox_configs_secure.json
  configs/clash_configs_all.yaml
  configs/clash_configs_tested.yaml
  configs/clash_configs_secure.yaml
  configs/xray_loadbalanced_config.json
  configs/xray_fragment_loadbalanced_config.json
  configs/xray_secure_loadbalanced_config.json
  configs/channel_stats.json
)
if [[ "$GENERATE_MAX_CONFIGS" == "true" ]]; then
  required_files+=(
    configs/proxy_configs_max.txt
    configs/singbox_configs_max.json
    configs/clash_configs_max.yaml
    configs/xray_loadbalanced_config_max.json
  )
fi
for file in "${required_files[@]}"; do
  if [[ ! -s "$file" ]]; then
    echo "Required output is missing or empty: $file" >&2
    exit 1
  fi
done

for file in \
  configs/location_cache.json \
  configs/singbox_configs_all.json \
  configs/singbox_configs_tested.json \
  configs/singbox_configs_secure.json \
  configs/xray_loadbalanced_config.json \
  configs/xray_fragment_loadbalanced_config.json \
  configs/xray_secure_loadbalanced_config.json \
  configs/channel_stats.json; do
  python -m json.tool "$file" > /dev/null
done
if [[ "$GENERATE_MAX_CONFIGS" == "true" ]]; then
  python -m json.tool configs/singbox_configs_max.json > /dev/null
  python -m json.tool configs/xray_loadbalanced_config_max.json > /dev/null
fi

python src/generate_charts.py
test -s assets/channel_stats_chart.svg
test -s assets/performance_report.html
