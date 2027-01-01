import os
import time
import json
import logging
import re
import sys
from urllib.parse import quote, urljoin, urlparse
from url_security import PinnedHTTPSAdapter, UnsafeURLError, safe_url_label, validate_public_https_url
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Optional, Set
import requests
from bs4 import BeautifulSoup
from config import ProxyConfig, ChannelConfig
from config_validator import ConfigValidator
import config_parser as parser

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('proxy_fetcher.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

RETRYABLE_STATUS_CODES = {408, 429}

class ConfigFetcher:
    def __init__(self, config: ProxyConfig):
        self.config = config
        self.validator = ConfigValidator()
        self.protocol_counts: Dict[str, int] = {p: 0 for p in config.SUPPORTED_PROTOCOLS}
        self.seen_configs: Set[str] = set()
        self.channel_protocol_counts: Dict[str, Dict[str, int]] = {}
        self.session = requests.Session()
        self.session.trust_env = False
        self.session.mount("https://", PinnedHTTPSAdapter())
        self.session.headers.update(config.HEADERS)

    def remove_duplicates_by_endpoint(self, configs: List[str]) -> List[str]:
        """
        حذف هوشمند کانفیگ‌های تکراری بر اساس آی‌پی و پورت (Endpoint)
        تا اگر سروری با نام‌های مختلف یا لینک‌های متعدد تکرار شد، فقط یک نمونه نگه داشته شود.
        """
        unique_endpoints = set()
        filtered_configs = []

        for cfg in configs:
            match = re.search(r'@([^:]+):(\d+)', cfg)
            if match:
                host, port = match.groups()
            else:
                match = re.search(r'//([^@]+)@?([^:]+):(\d+)', cfg)
                if match:
                    host, port = match.group(2), match.group(3)

            if match:
                endpoint = f"{host}:{port}"
                if endpoint not in unique_endpoints:
                    unique_endpoints.add(endpoint)
                    filtered_configs.append(cfg)
            else:
                filtered_configs.append(cfg)

        return filtered_configs

    def extract_config(self, text: str, start_index: int, protocol: str) -> Optional[str]:
        try:
            remaining_text = text[start_index:]
            configs = self.validator.split_configs(remaining_text)
            
            for config in configs:
                if config.startswith(protocol):
                    clean_config = self.validator.clean_config(config)
                    if self.validator.validate_protocol_config(clean_config, protocol):
                        return clean_config
            return None
        except Exception as e:
            logger.error(f"Error in extract_config: {str(e)}")
            return None

    def _request_with_redirects(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        max_bytes: int = 5 * 1024 * 1024
    ) -> requests.Response:
        current_url = url
        request_headers = dict(headers or {})

        for redirect_count in range(6):
            validate_public_https_url(current_url)
            response = self.session.get(
                current_url,
                headers=request_headers,
                timeout=(10, self.config.REQUEST_TIMEOUT),
                allow_redirects=False,
                stream=True
            )

            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("Location")
                response.close()
                if not location:
                    raise UnsafeURLError("Redirect response has no Location header")
                next_url = urljoin(current_url, location)
                current_host = urlparse(current_url).hostname
                next_host = urlparse(next_url).hostname
                if current_host and next_host and current_host.lower() != next_host.lower():
                    request_headers.pop("Authorization", None)
                current_url = next_url
                continue

            try:
                response.raise_for_status()
            except requests.HTTPError:
                response.close()
                raise

            content_length = response.headers.get("Content-Length")
            if content_length:
                try:
                    declared_length = int(content_length)
                except ValueError:
                    declared_length = None
                if declared_length is not None and declared_length > max_bytes:
                    response.close()
                    raise UnsafeURLError("Source response exceeds the configured size limit")

            chunks = []
            total_bytes = 0
            try:
                for chunk in response.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    total_bytes += len(chunk)
                    if total_bytes > max_bytes:
                        raise UnsafeURLError("Source response exceeds the configured size limit")
                    chunks.append(chunk)
            except Exception:
                response.close()
                raise

            response._content = b"".join(chunks)
            response._content_consumed = True
            response.close()
            return response

        raise UnsafeURLError("Too many redirects")

    def fetch_with_retry(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        max_bytes: int = 5 * 1024 * 1024
    ) -> Optional[requests.Response]:
        backoff = 1
        for attempt in range(self.config.MAX_RETRIES):
            try:
                return self._request_with_redirects(url, headers=headers, max_bytes=max_bytes)
            except UnsafeURLError as exc:
                logger.error("Blocked unsafe source URL %s (%s)", safe_url_label(url), type(exc).__name__)
                return None
            except requests.exceptions.HTTPError as exc:
                status_code = exc.response.status_code if exc.response is not None else None
                is_retryable = status_code is not None and (
                    status_code in RETRYABLE_STATUS_CODES or status_code >= 500
                )
                if not is_retryable:
                    logger.error("Failed to fetch %s: permanent HTTP error %s", safe_url_label(url), status_code)
                    return None
                if attempt == self.config.MAX_RETRIES - 1:
                    logger.error(
                        "Failed to fetch %s after %s attempts (error=%s)",
                        safe_url_label(url), self.config.MAX_RETRIES, type(exc).__name__
                    )
                    return None
                wait_time = min(self.config.RETRY_DELAY * backoff, 60)
                logger.warning(
                    "Attempt %s failed with HTTP %s, retrying in %ss",
                    attempt + 1, status_code, wait_time
                )
                time.sleep(wait_time)
                backoff *= 2
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
                if attempt == self.config.MAX_RETRIES - 1:
                    logger.error(
                        "Failed to fetch configured source after %s attempts (%s)",
                        self.config.MAX_RETRIES, type(exc).__name__
                    )
                    return None
                wait_time = min(self.config.RETRY_DELAY * backoff, 60)
                logger.warning(
                    "Attempt %s failed, retrying in %ss (error=%s)",
                    attempt + 1, wait_time, type(exc).__name__
                )
                time.sleep(wait_time)
                backoff *= 2
            except requests.RequestException as exc:
                logger.error("Failed to fetch %s: non-retryable request error (%s)", safe_url_label(url), type(exc).__name__)
                return None
        return None

    def fetch_ssconf_configs(self, url: str) -> List[str]:
        https_url = self.validator.convert_ssconf_to_https(url)
        configs = []
        
        response = self.fetch_with_retry(https_url)
        if response and response.text.strip():
            text = response.text.strip()
            if self.validator.is_base64(text):
                decoded = self.validator.decode_base64_text(text)
                if decoded:
                    text = decoded
            
            if text.startswith('ss://'):
                configs.append(text)
            else:
                configs.extend(self.validator.split_configs(text))
            
        return configs

    def check_and_decode_base64(self, text: str) -> str:
        if self.validator.is_base64(text):
            decoded = self.validator.decode_base64_text(text)
            if decoded:
                return decoded
        return text

    def is_github_repository_url(self, url: str) -> bool:
        parsed = urlparse(url)
        if parsed.netloc.lower() not in {"github.com", "www.github.com"}:
            return False
        parts = [part for part in parsed.path.strip("/").split("/") if part]
        return len(parts) == 2

    def fetch_github_repository_text(self, url: str) -> Optional[str]:
        parsed = urlparse(url)
        parts = [part for part in parsed.path.strip("/").split("/") if part]
        if len(parts) != 2:
            return None
        owner, repo = parts
        headers = {"Accept": "application/vnd.github+json"}
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"

        try:
            repo_response = self.fetch_with_retry(
                f"https://api.github.com/repos/{quote(owner, safe='')}/{quote(repo, safe='')}",
                headers=headers
            )
            if repo_response is None:
                return None
            branch = repo_response.json().get("default_branch", "main")
            tree_url = (
                f"https://api.github.com/repos/{quote(owner, safe='')}/{quote(repo, safe='')}"
                f"/git/trees/{quote(branch, safe='')}?recursive=1"
            )
            tree_response = self.fetch_with_retry(tree_url, headers=headers)
            if tree_response is None:
                return None
            tree = tree_response.json().get("tree", [])
        except (requests.RequestException, ValueError) as exc:
            logger.warning("Could not discover config files in a configured GitHub source (%s)", type(exc).__name__)
            return None

        extensions = (".txt", ".yaml", ".yml", ".json", ".conf", ".list", ".sub")
        excluded = {".github", "docs", "assets", "images", "test", "tests", "readme", "license", "examples"}
        candidates = []
        keywords = ("config", "proxy", "v2ray", "vless", "vmess", "sub", "all", "base64",
                    "clash", "mihomo", "vpn", "node", "mix", "server", "free")
        for item in tree:
            path = item.get("path", "")
            lower = path.lower()
            name = lower.rsplit("/", 1)[-1]
            if item.get("type") != "blob" or not lower.endswith(extensions):
                continue
            if any(part in excluded for part in lower.split("/")) or item.get("size", 0) > 2_000_000:
                continue
            if not any(word in lower for word in keywords):
                continue
            score = sum(2 for word in ("all", "sub", "base64", "mix", "proxy", "config", "v2ray", "vpn", "server", "free") if word in name)
            candidates.append((score, path, item.get("size", 0)))
        candidates.sort(key=lambda item: (-item[0], item[2], item[1]))
        selected = candidates[:10]
        if not selected:
            logger.warning("No likely config files found in a configured GitHub source")
            return None

        texts = []
        total_bytes = 0
        for _, path, _ in selected:
            raw_url = f"https://raw.githubusercontent.com/{owner}/{repo}/{quote(branch, safe='')}/{quote(path, safe='/')}"
            try:
                response = self.fetch_with_retry(raw_url, max_bytes=2_000_000)
                if response is None:
                    continue
                content = response.text
                if content and not content.lstrip().lower().startswith(("<!doctype html", "<html")):
                    total_bytes += len(content.encode("utf-8", errors="ignore"))
                    if total_bytes > 5_000_000:
                        logger.warning("Stopped reading a configured GitHub source: 5 MB limit reached")
                        break
                    texts.append(content)
                    logger.info("Fetched a GitHub config candidate from a configured source")
            except requests.RequestException as exc:
                logger.warning("Failed to fetch a GitHub config candidate from a configured source (%s)", type(exc).__name__)
        return "\n".join(texts) if texts else None

    def fetch_configs_from_source(self, channel: ChannelConfig) -> List[str]:
        configs: List[str] = []
        channel.metrics.total_configs = 0
        channel.metrics.valid_configs = 0
        channel.metrics.unique_configs = 0
        channel.metrics.protocol_counts = {p: 0 for p in self.config.SUPPORTED_PROTOCOLS}
        
        start_time = time.time()
        
        if channel.url.startswith('ssconf://'):
            configs.extend(self.fetch_ssconf_configs(channel.url))
            if configs:
                response_time = time.time() - start_time
                self.config.update_channel_stats(channel, True, response_time)
            return configs

        if self.is_github_repository_url(channel.url):
            source_text = self.fetch_github_repository_text(channel.url)
            if not source_text:
                self.config.update_channel_stats(channel, False)
                return configs
        else:
            response = self.fetch_with_retry(channel.url)
            if not response:
                self.config.update_channel_stats(channel, False)
                return configs
            source_text = response.text

        response_time = time.time() - start_time
        
        if channel.is_telegram:
            soup = BeautifulSoup(source_text, 'html.parser')
            messages = soup.find_all('div', class_='tgme_widget_message_text')
            
            sorted_messages = sorted(
                messages,
                key=lambda message: self.extract_date_from_message(message) or datetime.min.replace(tzinfo=timezone.utc),
                reverse=True
            )
            
            for message in sorted_messages:
                if not message or not message.text:
                    continue
                
                message_date = self.extract_date_from_message(message)
                if not self.is_config_valid(message.text, message_date):
                    continue
                
                text = message.text
                text_parts = text.split()
                
                for part in text_parts:
                    part = part.strip()
                    if not part:
                        continue
                        
                    if part.startswith('ssconf://'):
                        ssconf_configs = self.fetch_ssconf_configs(part)
                        configs.extend(ssconf_configs)
                        channel.metrics.total_configs += len(ssconf_configs)
                    else:
                        decoded_part = self.check_and_decode_base64(part)
                        if decoded_part != part:
                            found_configs = self.validator.split_configs(decoded_part)
                            channel.metrics.total_configs += len(found_configs)
                            configs.extend(found_configs)
                
                found_configs = self.validator.split_configs(text)
                channel.metrics.total_configs += len(found_configs)
                configs.extend(found_configs)
        else:
            text = source_text
            text_parts = text.split()
            
            for part in text_parts:
                part = part.strip()
                if not part:
                    continue
                    
                decoded_part = self.check_and_decode_base64(part)
                if decoded_part != part:
                    found_configs = self.validator.split_configs(decoded_part)
                    channel.metrics.total_configs += len(found_configs)
                    configs.extend(found_configs)
            
            found_configs = self.validator.split_configs(text)
            channel.metrics.total_configs += len(found_configs)
            configs.extend(found_configs)
        
        deduped_configs = []
        seen_local = set()
        for config in configs:
            identity = parser.compute_identity(config)
            if identity not in seen_local:
                seen_local.add(identity)
                deduped_configs.append(config)
        configs = deduped_configs
        
        for config in configs[:]:
            for protocol in self.config.SUPPORTED_PROTOCOLS:
                if config.startswith(protocol):
                    processed_configs = self.process_config(config, channel)
                    if not processed_configs:
                        configs.remove(config)
                    break
        
        if len(configs) >= self.config.MIN_CONFIGS_PER_CHANNEL:
            self.config.update_channel_stats(channel, True, response_time)
            self.config.adjust_protocol_limits(channel)
        else:
            self.config.update_channel_stats(channel, False)
            logger.warning("Not enough configs found in configured source: %s configs", len(configs))
        
        return configs

    def process_config(self, config: str, channel: ChannelConfig) -> List[str]:
        processed_configs = []
        
        if config.startswith(('hy2://', 'hysteria2://')):
            config = self.validator.normalize_hysteria2_protocol(config)
            
        for protocol in self.config.SUPPORTED_PROTOCOLS:
            aliases = self.config.SUPPORTED_PROTOCOLS[protocol].get('aliases', [])
            protocol_match = False
            
            if config.startswith(protocol):
                protocol_match = True
            else:
                for alias in aliases:
                    if config.startswith(alias):
                        protocol_match = True
                        config = config.replace(alias, protocol, 1)
                        break
                        
            if protocol_match:
                if not self.config.is_protocol_enabled(protocol):
                    break
                if protocol == "vmess://":
                    config = self.validator.clean_vmess_config(config)
                
                clean_config = self.validator.clean_config(config)
                if self.validator.validate_protocol_config(clean_config, protocol):
                    channel.metrics.valid_configs += 1
                    channel.metrics.protocol_counts[protocol] = channel.metrics.protocol_counts.get(protocol, 0) + 1
                    
                    identity = parser.compute_identity(clean_config)
                    if identity not in self.seen_configs:
                        channel.metrics.unique_configs += 1
                        self.seen_configs.add(identity)
                        processed_configs.append(clean_config)
                        self.protocol_counts[protocol] += 1
                break
                
        return processed_configs

    def extract_date_from_message(self, message) -> Optional[datetime]:
        try:
            time_element = message.find_parent('div', class_='tgme_widget_message').find('time')
            if time_element and 'datetime' in time_element.attrs:
                return datetime.fromisoformat(time_element['datetime'].replace('Z', '+00:00'))
        except Exception:
            pass
        return None

    def is_config_valid(self, config_text: str, date: Optional[datetime]) -> bool:
        if not date:
            return True
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=self.config.MAX_CONFIG_AGE_DAYS)
        return date >= cutoff_date

    def balance_protocols(self, configs: List[str]) -> List[str]:
        protocol_configs: Dict[str, List[str]] = {p: [] for p in self.config.SUPPORTED_PROTOCOLS}
        for config in configs:
            if config.startswith(('hy2://', 'hysteria2://')):
                config = self.validator.normalize_hysteria2_protocol(config)
                
            for protocol in self.config.SUPPORTED_PROTOCOLS:
                if config.startswith(protocol):
                    protocol_configs[protocol].append(config)
                    break
        
        total_configs = sum(len(configs) for configs in protocol_configs.values())
        if total_configs == 0:
            return []
            
        balanced_configs: List[str] = []
        sorted_protocols = sorted(
            protocol_configs.items(),
            key=lambda x: (
                self.config.SUPPORTED_PROTOCOLS[x[0]]["priority"],
                len(x[1])
            ),
            reverse=True
        )
        
        for protocol, protocol_config_list in sorted_protocols:
            protocol_info = self.config.SUPPORTED_PROTOCOLS[protocol]
            if len(protocol_config_list) >= protocol_info["min_configs"]:
                max_configs = min(
                    protocol_info["max_configs"],
                    len(protocol_config_list)
                )
                balanced_configs.extend(protocol_config_list[:max_configs])
            elif protocol_info["flexible_max"] and len(protocol_config_list) > 0:
                balanced_configs.extend(protocol_config_list)
        
        return balanced_configs

    def fetch_all_configs(self) -> List[str]:
        all_configs: List[str] = []
        enabled_channels = self.config.get_enabled_channels()
        total_channels = len(enabled_channels)
        
        for idx, channel in enumerate(enabled_channels, 1):
            logger.info("Fetching configured source (%s/%s)", idx, total_channels)
            channel_configs = self.fetch_configs_from_source(channel)
            all_configs.extend(channel_configs)
            
            if idx < total_channels:
                time.sleep(2)
        
        if all_configs:
            # اعمال تابع حذف تکراری‌ها بر اساس آی‌پی و پورت پیش از بالانس کردن
            all_configs = self.remove_duplicates_by_endpoint(all_configs)
            
            all_configs = self.balance_protocols(sorted(set(all_configs)))
            if not self.config.use_maximum_power and self.config.specific_config_count > 0:
                all_configs = all_configs[:self.config.specific_config_count]
                logger.info(
                    "Applied configured candidate limit: %s configs",
                    len(all_configs)
                )
            return all_configs
        return []

def save_configs(configs: List[str], config: ProxyConfig):
    try:
        os.makedirs(os.path.dirname(config.OUTPUT_FILE), exist_ok=True)
        with open(config.OUTPUT_FILE, 'w', encoding='utf-8') as f:
            header = """//profile-title: base64:8J+RvUFub255bW91cy3wnZWP
//profile-update-interval: 1
//subscription-userinfo: upload=0; download=0; total=10737418240000000; expire=2546249531
//support-url: https://t.me/An0nymou3Bot
//profile-web-page-url: https://github.com/4n0nymou3

"""
            f.write(header)
            for cfg in configs:
                f.write(cfg + '\n\n')
        logger.info(f"Successfully saved {len(configs)} configs to {config.OUTPUT_FILE}")
    except Exception as e:
        logger.error(f"Error saving configs: {str(e)}")

def save_channel_stats(config: ProxyConfig, total_saved: int = None):
    try:
        history = []
        if os.path.exists(config.STATS_FILE):
            try:
                with open(config.STATS_FILE, 'r', encoding='utf-8') as f:
                    previous_stats = json.load(f)
                history = previous_stats.get('history', [])
            except Exception:
                history = []

        stats = {
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'channels': []
        }
        
        for channel in config.SOURCE_URLS:
            channel_stats = {
                'url': f"Source {len(stats['channels']) + 1:02d}",
                'enabled': channel.enabled,
                'metrics': {
                    'total_configs': channel.metrics.total_configs,
                    'valid_configs': channel.metrics.valid_configs,
                    'unique_configs': channel.metrics.unique_configs,
                    'avg_response_time': round(channel.metrics.avg_response_time, 2),
                    'success_count': channel.metrics.success_count,
                    'fail_count': channel.metrics.fail_count,
                    'overall_score': round(channel.metrics.overall_score, 2),
                    'last_success': channel.metrics.last_success_time.replace(tzinfo=timezone.utc).isoformat() if channel.metrics.last_success_time else None,
                    'protocol_counts': channel.metrics.protocol_counts
                }
            }
            stats['channels'].append(channel_stats)

        total_channels = len(stats['channels'])
        active_channels = sum(1 for c in stats['channels'] if c['enabled'])
        total_valid_configs = sum(c['metrics']['valid_configs'] for c in stats['channels'])
        avg_score = round(sum(c['metrics']['overall_score'] for c in stats['channels']) / max(1, total_channels), 2)
        avg_response_time = round(sum(c['metrics']['avg_response_time'] for c in stats['channels']) / max(1, total_channels), 2)

        history.append({
            'timestamp': stats['timestamp'],
            'active_channels': active_channels,
            'total_channels': total_channels,
            'total_valid_configs': total_valid_configs,
            'total_saved_configs': total_saved if total_saved is not None else total_valid_configs,
            'avg_score': avg_score,
            'avg_response_time': avg_response_time
        })
        stats['history'] = history[-100:]
            
        os.makedirs(os.path.dirname(config.STATS_FILE), exist_ok=True)
        with open(config.STATS_FILE, 'w', encoding='utf-8') as f:
            json.dump(stats, f, indent=2)
            
        logger.info(f"Channel statistics saved to {config.STATS_FILE}")
    except Exception as e:
        logger.error(f"Error saving channel statistics: {str(e)}")

def main():
    try:
        if '--maximum-power' in sys.argv[1:]:
            os.environ['SUB0_USE_MAXIMUM_POWER'] = 'true'
        config = ProxyConfig()
        fetcher = ConfigFetcher(config)
        configs = fetcher.fetch_all_configs()
        
        if configs:
            save_configs(configs, config)
            logger.info(f"Successfully processed {len(configs)} configs at {datetime.now(timezone.utc)}")
            
            for protocol, count in fetcher.protocol_counts.items():
                logger.info(f"{protocol}: {count} configs")
        else:
            logger.error("No valid configs found!")
            
        save_channel_stats(config, total_saved=len(configs) if configs else 0)
        
    except Exception as e:
        logger.error(f"Error in main execution: {str(e)}")

if __name__ == '__main__':
    main()
