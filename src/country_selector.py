import base64
import json
import logging
import os
import sys
from urllib.parse import quote, unquote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config_to_singbox

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

CONTROL_TYPES = {'selector', 'urltest', 'direct', 'block', 'dns'}
PROTOCOL_MAP = {
    'vless': 'VLESS',
    'trojan': 'Trojan',
    'vmess': 'VMess',
    'ss': 'SS',
    'hysteria2': 'Hysteria2',
    'hy2': 'Hysteria2',
}
COUNTER_KEYS = ('VLESS', 'Trojan', 'VMess', 'SS', 'Hysteria2')


def normalize_address(address):
    if not isinstance(address, str):
        return ''
    return address.strip().strip('[]').rstrip('.').lower()


def decode_flag_to_country_code(flag):
    if not isinstance(flag, str):
        return ''
    chars = list(flag)
    if len(chars) != 2 or any(not 0x1F1E6 <= ord(char) <= 0x1F1FF for char in chars):
        return ''
    return ''.join(chr(ord(char) - 0x1F1E6 + ord('A')) for char in chars)


def load_address_country_map(location_cache):
    address_country = {}
    if not isinstance(location_cache, dict):
        raise ValueError('Location cache must be a JSON object.')
    for address, value in location_cache.items():
        if not isinstance(value, (list, tuple)) or not value:
            continue
        country_code = decode_flag_to_country_code(value[0])
        normalized = normalize_address(address)
        if normalized and country_code:
            address_country[normalized] = country_code
    return address_country


def build_tag_to_config(config_lines):
    converter = config_to_singbox.ConfigToSingbox()
    counters = {key: 1 for key in COUNTER_KEYS}
    tag_to_config = {}

    for config in config_lines:
        protocol_key = config.split('://', 1)[0].lower()
        protocol_name = PROTOCOL_MAP.get(protocol_key)
        if not protocol_name:
            continue

        converted = converter.convert_to_singbox(
            config, counters[protocol_name], protocol_name
        )
        if converted:
            tag_to_config[converted['tag']] = config
            counters[protocol_name] += 1

    return tag_to_config


def label_config(config, country_code):
    base, separator, fragment = config.partition('#')
    label = country_code
    if separator and fragment:
        label = f'{country_code} - {unquote(fragment)}'
    return f'{base}#{quote(label, safe="-_.~")}'


def select_best_by_country(config_lines, location_cache, tested_config):
    outbounds = tested_config.get('outbounds')
    if not isinstance(outbounds, list):
        raise ValueError('Tested sing-box config has no outbounds list.')

    address_country = load_address_country_map(location_cache)
    tag_to_config = build_tag_to_config(config_lines)
    selected = {}

    # Tested proxy outbounds are ordered by median successful test latency.
    for outbound in outbounds:
        if not isinstance(outbound, dict) or outbound.get('type') in CONTROL_TYPES:
            continue

        config = tag_to_config.get(outbound.get('tag'))
        if not config:
            continue

        address = normalize_address(outbound.get('server'))
        country_code = address_country.get(address)
        if not country_code or country_code in selected:
            continue

        selected[country_code] = label_config(config, country_code)

    return selected


def build_header():
    title = base64.b64encode('Country - Best Server'.encode('utf-8')).decode('ascii')
    return (
        f'//profile-title: base64:{title}\n'
        '//profile-update-interval: 1\n'
        '//subscription-userinfo: upload=0; download=0; total=10737418240000000; expire=2546249531\n\n'
    )


def write_country_feed(output_file, selected):
    if not selected:
        raise ValueError('No tested country servers were selected; refusing to publish an empty feed.')

    os.makedirs(os.path.dirname(output_file) or '.', exist_ok=True)
    with open(output_file, 'w', encoding='utf-8', newline='\n') as output:
        output.write(build_header())
        for config in selected.values():
            output.write(config + '\n')

    logger.info(
        'Country feed contains %s best servers across %s countries: %s',
        len(selected), len(selected), ', '.join(sorted(selected))
    )


def main():
    if len(sys.argv) != 5:
        raise SystemExit(
            'Usage: python country_selector.py <tested_configs.txt> <location_cache.json> '
            '<tested_singbox.json> <country_output.txt>'
        )

    input_file, location_file, tested_file, output_file = sys.argv[1:]
    with open(input_file, 'r', encoding='utf-8') as source:
        config_lines = [
            line.strip() for line in source
            if line.strip() and not line.lstrip().startswith('//')
        ]
    with open(location_file, 'r', encoding='utf-8') as source:
        location_cache = json.load(source)
    with open(tested_file, 'r', encoding='utf-8') as source:
        tested_config = json.load(source)

    selected = select_best_by_country(config_lines, location_cache, tested_config)
    write_country_feed(output_file, selected)


if __name__ == '__main__':
    main()
