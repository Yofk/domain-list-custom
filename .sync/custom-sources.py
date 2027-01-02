#!/usr/bin/env python3
"""Fetch mandatory VPS domain-sets and merge them after upstream filtering.

Fetch once before generation: a DNS/HTTP/empty/malformed response must abort the
build before release upload. Keep the snapshot outside ./tmp*, which upstream
cleans. Merge last so explicit direct rules survive upstream proxy subtraction.
"""
import argparse
import hashlib
import ipaddress
import json
import os
import pathlib
import re
import time
import urllib.request

MAX_BYTES = 4 * 1024 * 1024
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")


def parse_domainset(text):
    rules = set()
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip().lower()
        if not line or line.startswith("#"):
            continue
        suffix = line.startswith("+.")
        domain = line[2:] if suffix else line
        labels = domain.split(".")
        try:
            ipaddress.ip_address(domain)
        except ValueError:
            pass
        else:
            raise ValueError(f"line {number}: IP addresses are not domain rules")
        if len(domain) > 253 or len(labels) < 2 or not all(LABEL.fullmatch(part) for part in labels):
            raise ValueError(f"line {number}: invalid domain-set entry")
        rules.add(f"{'DOMAIN-SUFFIX' if suffix else 'DOMAIN'},{domain}")
    if not rules:
        raise ValueError("required custom source contains no domain rules")
    return sorted(rules, key=str.casefold)


def download(url):
    for attempt in range(3):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "domain-list-custom/required-sources"})
            with urllib.request.urlopen(request, timeout=30) as response:
                data = response.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError("source exceeds size limit")
            return parse_domainset(data.decode("utf-8-sig"))
        except (OSError, ValueError) as exc:
            if attempt == 2:
                raise RuntimeError(f"required custom source failed: {url} ({type(exc).__name__})") from exc
            time.sleep(2 ** attempt)


def merge(sources, directory):
    # Consumers can put proxy before cn. Exclude only rules wholly covered by
    # explicit direct entries; never remove unrelated or broader proxy suffixes.
    direct = [rule.split(",", 1) for rule in sources.get("cn", [])]
    proxy_path = directory / "proxy.list"
    proxy_rules = proxy_path.read_text(encoding="utf-8").splitlines()
    kept = []
    for rule in proxy_rules:
        kind, _, domain = rule.partition(",")
        covered = any(
            kind in {"DOMAIN", "DOMAIN-SUFFIX"} and
            ((direct_kind == "DOMAIN-SUFFIX" and (domain == value or domain.endswith("." + value))) or
             (direct_kind == "DOMAIN" and kind == "DOMAIN" and domain == value))
            for direct_kind, value in direct
        )
        if not covered:
            kept.append(rule)
    if not kept:
        raise ValueError("generated proxy.list is empty after direct exclusions")
    proxy_path.write_text("\n".join(kept) + "\n", encoding="utf-8")
    print(f"proxy: excluded {len(proxy_rules) - len(kept)} rules covered by explicit direct rules")
    for name, additions in sources.items():
        if name not in {"cn", "media"} or not additions:
            raise ValueError("invalid custom source snapshot")
        path = directory / f"{name}.list"
        original = set(path.read_text(encoding="utf-8").splitlines())
        if not original:
            raise ValueError(f"generated {name}.list is empty")
        path.write_text("\n".join(sorted(original | set(additions), key=str.casefold)) + "\n", encoding="utf-8")
        actual = set(path.read_text(encoding="utf-8").splitlines())
        if not set(additions) <= actual:
            raise RuntimeError(f"{name}: custom rules missing from final output")
        print(f"{name}: verified {len(additions)} custom rules; {len(actual)} final rules")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("fetch", "merge"))
    parser.add_argument("snapshot", type=pathlib.Path)
    parser.add_argument("directory", type=pathlib.Path, nargs="?", default=pathlib.Path("domains"))
    args = parser.parse_args()
    if args.operation == "fetch":
        sources = {name: download(os.environ[key]) for name, key in (("cn", "cn_extra"), ("media", "media_extra_domainset2"))}
        payload = json.dumps(sources, ensure_ascii=True, indent=2) + "\n"
        args.snapshot.write_text(payload, encoding="utf-8")
        print("Required custom sources fetched:", {key: len(value) for key, value in sources.items()}, "sha256=" + hashlib.sha256(payload.encode()).hexdigest())
    else:
        sources = json.loads(args.snapshot.read_text(encoding="utf-8"))
        if set(sources) != {"cn", "media"}:
            raise ValueError("custom source snapshot must include cn and media")
        merge(sources, args.directory)


if __name__ == "__main__":
    main()
