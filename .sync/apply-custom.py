#!/usr/bin/env python3
"""Re-apply local customizations onto the upstream build.yml.

Used by .github/workflows/sync.yml after a hard reset to upstream.
Idempotent.  Exits non-zero (loud failure) if an expected anchor is gone, so a
human updates this script instead of silently losing the VPS custom sources.

2026-12-05: upstream 1dd54b5 ("删除停止更新的源；优化源") rewrote build.yml —
it dropped every blackmatrix7/ios_rule_script source and the whole
`temp-*-sort-suffix` pipeline; media/ai/private/tiktok/... now emit complete
`DOMAIN-SUFFIX,x` / `DOMAIN,x` lines straight into ./domains/*.list.

Anchors below follow that new layout.  Besides our own VPS sources, this script
re-adds the blackmatrix7 lists whose content our router/mihomo rule-sets still
depend on (media/private/tiktok/youtube/games/ai), so following upstream does
not silently shrink live routing rules.
"""
import sys
import pathlib

path = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".github/workflows/build.yml")
text = path.read_text(encoding="utf-8")

MARK = "自定义源（VPS）"
if MARK in text:
    required = (
        "https://mihomo.022002.xyz/custom-sources/direct.txt",
        "https://mihomo.022002.xyz/custom-sources/download.txt",
        "python3 .sync/custom-sources.py fetch .custom-sources.json",
        "python3 .sync/custom-sources.py merge .custom-sources.json ./domains",
    )
    if not all(item in text for item in required) or "mihomo.deng2z.xyz" in text:
        sys.exit("ERROR: stale custom sources; re-apply this script to a clean upstream build.yml")
    print("custom sources already present; nothing to do")
    sys.exit(0)

BM = "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Clash"
ONLY_DOMAIN_RULES = "grep -E '^(DOMAIN|DOMAIN-SUFFIX|DOMAIN-KEYWORD),'"

# `+.domain` 或裸域名 -> `DOMAIN-SUFFIX,domain`
NORM_SUFFIX = ("awk '{ if ($0 ~ /^\\+\\./) print \"DOMAIN-SUFFIX,\" substr($0,3); "
               "else print \"DOMAIN-SUFFIX,\" $0 }'")

ENV_ANCHOR = (
    '          echo "cn=https://raw.githubusercontent.com/felixonmars/'
    'dnsmasq-china-list/master/accelerated-domains.china.conf" >> "${GITHUB_ENV}"\n'
)
ENV_BLOCK = [
    ENV_ANCHOR,  # 必须原样保留上游的 cn 定义（下面的 cn 步骤依赖它）
    "          # ===== 自定义源（VPS）=====\n",
    '          echo "media_extra_domainset1=https://ruleset.skk.moe/Clash/domainset/download.txt" >> "${GITHUB_ENV}"\n',
    '          echo "media_extra_domainset2=https://mihomo.022002.xyz/custom-sources/download.txt" >> "${GITHUB_ENV}"\n',
    '          echo "cn_extra=https://mihomo.022002.xyz/custom-sources/direct.txt" >> "${GITHUB_ENV}"\n',
    # 上游 1dd54b5 删掉了 cn2 定义，但 cn-lite 步骤仍在引用它（curl "" 静默失败，
    # 导致 cn-lite 少了 blackmatrix7 China.list 的内容）。这里补回。
    '          echo "cn2=%s/China/China.list" >> "${GITHUB_ENV}"\n' % BM,
    '          echo "bm_globalmedia=%s/GlobalMedia/GlobalMedia.list" >> "${GITHUB_ENV}"\n' % BM,
    '          echo "bm_lan=%s/Lan/Lan.list" >> "${GITHUB_ENV}"\n' % BM,
    '          echo "bm_tiktok=%s/TikTok/TikTok.list" >> "${GITHUB_ENV}"\n' % BM,
    '          echo "bm_youtube=%s/YouTube/YouTube.list" >> "${GITHUB_ENV}"\n' % BM,
    '          echo "bm_game=%s/Game/Game.list" >> "${GITHUB_ENV}"\n' % BM,
    '          echo "bm_steamcn=%s/SteamCN/SteamCN.list" >> "${GITHUB_ENV}"\n' % BM,
    '          echo "ai_extra=https://raw.githubusercontent.com/ACL4SSR/ACL4SSR/master/Clash/Ruleset/AI.list" >> "${GITHUB_ENV}"\n',
]

MEDIA_ANCHOR = "          sort --ignore-case ./tmp/temp-media.txt > ./domains/media.list\n"
MEDIA_BLOCK = [
    "          # ========== 自定义 media 源（VPS + GlobalMedia）==========\n",
    '          curl -fsSL "${media_extra_domainset1}" | grep -v \'^#\' | grep -v \'^$\' | grep -v \'^DOMAIN\' | grep -v \'ruleset.skk.moe\' | grep -v \'_\' | ' + NORM_SUFFIX + " >> ./tmp/temp-media.txt\n",
    '          curl -fsSL "${bm_globalmedia}" | ' + ONLY_DOMAIN_RULES + " >> ./tmp/temp-media.txt\n",
    "          sort --ignore-case -u ./tmp/temp-media.txt > ./domains/media.list\n",
]

AI_ANCHOR = "          sort --ignore-case ./tmp/temp-ai.txt > ./domains/ai.list\n"
AI_BLOCK = [
    "          # ========== 自定义 ai 源（ACL4SSR）==========\n",
    '          curl -fsSL "${ai_extra}" | ' + ONLY_DOMAIN_RULES + " >> ./tmp/temp-ai.txt\n",
    "          sort --ignore-case -u ./tmp/temp-ai.txt > ./domains/ai.list\n",
]

# 2026-12-24: upstream 728a315 把 private 拆成 suffix / other 两条管线
# (temp-private-suffix.txt -> private-suffix.txt, temp-private-other.txt -> private-other.txt),
# 下游由「Remove redundant domains」统一出 ./domains/private.list。
PRIVATE_SUFFIX_ANCHOR = "          sort --ignore-case -u ./tmp/temp-private-suffix.txt > ./tmp/private-suffix.txt\n"
PRIVATE_SUFFIX_BLOCK = [
    "          # ========== 自定义 private 源（Lan，suffix）==========\n",
    '          curl -fsSL "${bm_lan}" | grep -E \'^DOMAIN-SUFFIX,\' | sed \'s/^DOMAIN-SUFFIX,//\' >> ./tmp/temp-private-suffix.txt\n',
    PRIVATE_SUFFIX_ANCHOR,
]
PRIVATE_OTHER_ANCHOR = "          sort --ignore-case -u ./tmp/temp-private-other.txt > ./tmp/private-other.txt\n"
PRIVATE_OTHER_BLOCK = [
    "          # ========== 自定义 private 源（Lan，DOMAIN/KEYWORD）==========\n",
    '          curl -fsSL "${bm_lan}" | grep -E \'^(DOMAIN|DOMAIN-KEYWORD),\' >> ./tmp/temp-private-other.txt\n',
    PRIVATE_OTHER_ANCHOR,
]

TIKTOK_ANCHOR = "          sort --ignore-case ./tmp/temp-tiktok.txt > ./domains/tiktok.list\n"
TIKTOK_BLOCK = [
    "          # ========== 自定义 tiktok 源（TikTok）==========\n",
    '          curl -fsSL "${bm_tiktok}" | ' + ONLY_DOMAIN_RULES + " >> ./tmp/temp-tiktok.txt\n",
    "          sort --ignore-case -u ./tmp/temp-tiktok.txt > ./domains/tiktok.list\n",
]

YOUTUBE_ANCHOR = "          sort --ignore-case ./tmp/temp-youtube.txt > ./domains/youtube.list\n"
YOUTUBE_BLOCK = [
    "          # ========== 自定义 youtube 源（YouTube）==========\n",
    '          curl -fsSL "${bm_youtube}" | ' + ONLY_DOMAIN_RULES + " >> ./tmp/temp-youtube.txt\n",
    "          sort --ignore-case -u ./tmp/temp-youtube.txt > ./domains/youtube.list\n",
]

GAMES_CN_SUFFIX_ANCHOR = "          sort --ignore-case -u ./tmp/temp-games-cn-suffix.txt > ./tmp/games-cn-suffix.txt\n"
GAMES_CN_SUFFIX_BLOCK = [
    "          # ========== 自定义 games-cn 源（SteamCN）==========\n",
    '          curl -fsSL "${bm_steamcn}" | grep -E \'^DOMAIN-SUFFIX,\' | sed \'s/^DOMAIN-SUFFIX,//\' >> ./tmp/temp-games-cn-suffix.txt\n',
    "          sort --ignore-case -u ./tmp/temp-games-cn-suffix.txt > ./tmp/games-cn-suffix.txt\n",
]
GAMES_CN_OTHER_ANCHOR = "          sort --ignore-case -u ./tmp/temp-games-cn-other.txt > ./tmp/games-cn-other.txt\n"
GAMES_CN_OTHER_BLOCK = [
    "          # ========== 自定义 games-cn 源（SteamCN，DOMAIN/KEYWORD）==========\n",
    '          curl -fsSL "${bm_steamcn}" | grep -E \'^(DOMAIN|DOMAIN-KEYWORD),\' >> ./tmp/temp-games-cn-other.txt\n',
    "          sort --ignore-case -u ./tmp/temp-games-cn-other.txt > ./tmp/games-cn-other.txt\n",
]

GAMES_SUFFIX_ANCHOR = "          sort --ignore-case -u ./tmp/temp-games-suffix.txt > ./tmp/games-suffix.txt\n"
GAMES_SUFFIX_BLOCK = [
    "          # ========== 自定义 games 源（Game）==========\n",
    '          curl -fsSL "${bm_game}" | grep -E \'^DOMAIN-SUFFIX,\' | sed \'s/^DOMAIN-SUFFIX,//\' >> ./tmp/temp-games-suffix.txt\n',
    "          sort --ignore-case -u ./tmp/temp-games-suffix.txt > ./tmp/games-suffix.txt\n",
]
GAMES_OTHER_ANCHOR = "          sort --ignore-case -u ./tmp/temp-games-other.txt > ./tmp/games-other.txt\n"
GAMES_OTHER_BLOCK = [
    "          # ========== 自定义 games 源（Game，DOMAIN/KEYWORD）==========\n",
    '          curl -fsSL "${bm_game}" | grep -E \'^(DOMAIN|DOMAIN-KEYWORD),\' >> ./tmp/temp-games-other.txt\n',
    "          sort --ignore-case -u ./tmp/temp-games-other.txt > ./tmp/games-other.txt\n",
]

FETCH_ANCHOR = "      - name: Setup Go\n"
FETCH_BLOCK = [
    "      - name: Fetch required custom sources\n",
    "        run: |\n",
    "          python3 -m unittest discover -s .sync -p 'test_*.py'\n",
    "          python3 .sync/custom-sources.py fetch .custom-sources.json\n",
    "        shell: bash\n",
    "\n",
    FETCH_ANCHOR,
]

MERGE_ANCHOR = "      - name: Release and upload `domains` assets\n"
MERGE_BLOCK = [
    "      - name: Merge and verify required custom rules after upstream filtering\n",
    "        run: python3 .sync/custom-sources.py merge .custom-sources.json ./domains\n",
    "        shell: bash\n",
    "\n",
    MERGE_ANCHOR,
]

# (label, anchor line, replacement block) — 每处都必须是唯一锚点
PATCHES = [
    ("env", ENV_ANCHOR, ENV_BLOCK),
    ("fetch-required", FETCH_ANCHOR, FETCH_BLOCK),
    ("merge-required", MERGE_ANCHOR, MERGE_BLOCK),
    ("media", MEDIA_ANCHOR, MEDIA_BLOCK),
    ("ai", AI_ANCHOR, AI_BLOCK),
    ("private-suffix", PRIVATE_SUFFIX_ANCHOR, PRIVATE_SUFFIX_BLOCK),
    ("private-other", PRIVATE_OTHER_ANCHOR, PRIVATE_OTHER_BLOCK),
    ("tiktok", TIKTOK_ANCHOR, TIKTOK_BLOCK),
    ("youtube", YOUTUBE_ANCHOR, YOUTUBE_BLOCK),
    ("games-suffix", GAMES_SUFFIX_ANCHOR, GAMES_SUFFIX_BLOCK),
    ("games-other", GAMES_OTHER_ANCHOR, GAMES_OTHER_BLOCK),
    ("games-cn-suffix", GAMES_CN_SUFFIX_ANCHOR, GAMES_CN_SUFFIX_BLOCK),
    ("games-cn-other", GAMES_CN_OTHER_ANCHOR, GAMES_CN_OTHER_BLOCK),
]

lines = text.splitlines(keepends=True)

problems = []
for label, anchor, _ in PATCHES:
    if lines.count(anchor) != 1:
        problems.append((label, anchor.strip()))
if problems:
    sys.stderr.write("ERROR: expected exactly one anchor line for each of:\n")
    for label, anchor in problems:
        sys.stderr.write("  - %s: %s\n" % (label, anchor))
    sys.stderr.write("Upstream build.yml changed; update .sync/apply-custom.py before syncing.\n")
    sys.exit(1)

# 自下而上替换，避免行号漂移
for label, anchor, block in reversed(PATCHES):
    idx = lines.index(anchor)
    lines[idx:idx + 1] = block

path.write_text("".join(lines), encoding="utf-8")
print("custom sources re-applied to %s" % path)
