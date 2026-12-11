#!/usr/bin/env python3
"""Rebuild the shared list of open, not-yet-worked Erdős problems.

Usage (run from anywhere inside a clone of solved-conjectures with `gh` logged in):

    python3 research/erdos-open-problem-screening/screen_erdos.py tables
    python3 research/erdos-open-problem-screening/screen_erdos.py statements --out ~/erdos-open-problems/statements

`tables` rewrites candidates.tsv and excluded.tsv next to this script from
  * the public status database (teorth/erdosproblems, data/problems.yaml),
  * every `erdosproblems.com/<n>` link on origin/main and origin/research,
  * every such link in the title or body of an issue or pull request,
  * verdicts.tsv next to this script (hand-maintained screening verdicts).

`statements` downloads the statement page text of every candidate to a local
directory, one request at a time with a pause. The statement text belongs to
erdosproblems.com, so it is not committed here.

`formal --repo <clone of google-deepmind/formal-conjectures>` rewrites
formal_status.tsv: for every problem with a Lean file there, which formalized
statements are tagged `research open` and which `research solved`. That repository
records many 2026 resolutions that the status database still lists as open, so
`tables` excludes a problem whose file has no open statement left.

Needs Python 3.9+, PyYAML, git and the GitHub CLI.
"""
import argparse
import collections
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
YAML_URL = 'https://raw.githubusercontent.com/teorth/erdosproblems/main/data/problems.yaml'
LINK = r'erdosproblems\.com/(?:latex/|forum/thread/|forum/discuss/)?(\d+)'
SELF_DIR = 'research/erdos-open-problem-screening/'
GREP_LINK = r'erdosproblems\.com/(latex/|forum/thread/|forum/discuss/)?[0-9]+'  # same, as a POSIX ERE
UA = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) research-script'}
# Verdicts that take a problem off the candidate list.
BLOCKING = {'claimed-elsewhere', 'resolved-elsewhere', 'in-progress', 'hard', 'ruled-out'}


def run(cmd, cwd=None):
    return subprocess.run(cmd, capture_output=True, text=True, check=True, cwd=cwd).stdout


def load_status():
    import yaml
    raw = urllib.request.urlopen(urllib.request.Request(YAML_URL, headers=UA), timeout=60).read()
    return yaml.safe_load(raw)


def repo_links():
    """number -> set of 'branch:top-level location' that link the problem."""
    out = collections.defaultdict(set)
    # Search from the repository root: inside a subdirectory `git grep -- .` covers only that subdirectory.
    top_dir = run(['git', 'rev-parse', '--show-toplevel'], cwd=HERE).strip()
    run(['git', 'fetch', 'origin', '--quiet'], cwd=top_dir)
    for branch in ('main', 'research'):
        try:
            hits = run(['git', 'grep', '-oE', GREP_LINK, f'origin/{branch}', '--', '.'], cwd=top_dir)
        except subprocess.CalledProcessError:
            continue
        for line in hits.splitlines():
            m = re.match(r'origin/[^:]+:(.*?):.*?(\d+)$', line)
            if not m:
                continue
            if m.group(1).startswith(SELF_DIR):
                continue  # this directory's own tables link every open problem
            parts = m.group(1).split('/')
            top = '/'.join(parts[:2]) if parts[0] in ('research', 'results', 'docs', 'work') and len(parts) > 1 else parts[0]
            out[int(m.group(2))].add(f'{branch}:{top}')
    return out


def issue_links():
    """number -> list of '#issue (state)' whose title or body links the problem."""
    out = collections.defaultdict(set)
    for kind in ('issue', 'pr'):
        items = json.loads(run(['gh', kind, 'list', '--state', 'all', '--limit', '5000',
                                '--json', 'number,title,body,state']))
        for it in items:
            text = it['title'] + ' ' + (it.get('body') or '')
            for n in set(re.findall(LINK, text)):
                out[int(n)].add(f"{'PR ' if kind == 'pr' else ''}#{it['number']} ({it['state'].lower()})")
    return out


def load_verdicts():
    out = collections.defaultdict(list)
    path = os.path.join(HERE, 'verdicts.tsv')
    if not os.path.exists(path):
        return out
    for i, line in enumerate(open(path, encoding='utf8')):
        if i == 0 or not line.strip() or line.startswith('#'):
            continue
        cols = line.rstrip('\n').split('\t')
        if len(cols) < 4:
            continue
        out[int(cols[0])].append((cols[1], cols[2], cols[3]))
    return out


def load_formal():
    """number -> (open statement names, solved statement names) from formal_status.tsv."""
    out = {}
    path = os.path.join(HERE, 'formal_status.tsv')
    if not os.path.exists(path):
        return out
    for i, line in enumerate(open(path, encoding='utf8')):
        cols = line.rstrip('\n').split('\t')
        if i == 0 or len(cols) < 3:
            continue
        out[int(cols[0])] = ([x for x in cols[1].split(' ') if x], [x for x in cols[2].split(' ') if x])
    return out


def formal(args):
    root = os.path.join(os.path.expanduser(args.repo), 'FormalConjectures', 'ErdosProblems')
    pat = re.compile(r'@\[category\s+([^\],]*?)(?:,[^\]]*)?\]\s*(?:theorem|lemma)\s+([\w.\']+)', re.S)
    rows = []
    for name in os.listdir(root):
        m = re.fullmatch(r'(\d+)\.lean', name)
        if not m:
            continue
        text = open(os.path.join(root, name), encoding='utf8').read()
        opened, solved = [], []
        for cat, thm in pat.findall(text):
            cat = ' '.join(cat.split())
            if cat.startswith('research open'):
                opened.append(thm)
            elif cat.startswith('research solved'):
                solved.append(thm)
        rows.append((int(m.group(1)), opened, solved))
    rows.sort()
    with open(os.path.join(HERE, 'formal_status.tsv'), 'w', encoding='utf8') as fh:
        fh.write('number\topen_statements\tsolved_statements\n')
        for n, opened, solved in rows:
            fh.write(f"{n}\t{' '.join(opened)}\t{' '.join(solved)}\n")
    print(f'{len(rows)} problem files; {sum(1 for r in rows if not r[1])} with no open statement')


def tables(_args):
    status = load_status()
    repo, issues, verdicts = repo_links(), issue_links(), load_verdicts()
    formal_status = load_formal()
    cand, excl = [], []
    for p in status:
        n = int(p['number'])
        if p['status']['state'] != 'open':
            continue
        forum = p.get('forum') or {}
        base = [n, forum.get('posts', 0), forum.get('proof_claims', 0), p['prize'],
                ', '.join(p['tags']), f'https://www.erdosproblems.com/{n}']
        reasons = []
        if n in issues:
            reasons.append('repo ' + ', '.join(sorted(issues[n])))
        if n in repo:
            locs = sorted(repo[n])
            reasons.append('linked in ' + ', '.join(locs[:4]) + (' ...' if len(locs) > 4 else ''))
        notes = []
        if n in formal_status:
            opened, solved = formal_status[n]
            if not opened and solved:
                reasons.append('formal-conjectures tags every formalized statement solved: ' + ', '.join(solved[:4]))
            elif opened:
                notes.append('open in formal-conjectures: ' + ', '.join(opened[:6]))
        for date, verdict, note in verdicts.get(n, []):
            if verdict in BLOCKING:
                reasons.append(f'{verdict} ({date}): {note}')
            else:
                notes.append(f'{verdict} ({date}): {note}')
        if reasons:
            excl.append(base + ['; '.join(reasons)])
        else:
            cand.append(base + ['; '.join(notes)])
    with open(os.path.join(HERE, 'candidates.tsv'), 'w', encoding='utf8') as fh:
        fh.write('number\tforum_posts\tproof_claims\tprize\ttags\tlink\tnotes\n')
        for r in cand:
            fh.write('\t'.join(str(x) for x in r) + '\n')
    with open(os.path.join(HERE, 'excluded.tsv'), 'w', encoding='utf8') as fh:
        fh.write('number\tforum_posts\tproof_claims\tprize\ttags\tlink\treason\n')
        for r in excl:
            fh.write('\t'.join(str(x) for x in r) + '\n')
    print(f'open: {len(cand) + len(excl)}  candidates: {len(cand)}  excluded: {len(excl)}')


def clean(page):
    page = re.sub(r'<script.*?</script>', '', page, flags=re.S)
    page = re.sub(r'<style.*?</style>', '', page, flags=re.S)
    text = html.unescape(re.sub(r'<[^>]+>', '\n', page))
    text = re.sub(r'\n\s*\n+', '\n', text)
    i, j = text.find('Random'), text.rfind('Back to the problem')
    return text[i + 6:j].strip() if i >= 0 else text


def statements(args):
    out = os.path.expanduser(args.out)
    os.makedirs(out, exist_ok=True)
    rows = list(open(os.path.join(HERE, 'candidates.tsv'), encoding='utf8'))[1:]
    for row in rows:
        n = row.split('\t')[0]
        path = os.path.join(out, f'{n}.txt')
        if os.path.exists(path) and os.path.getsize(path) > 50:
            continue
        for attempt in range(4):
            try:
                req = urllib.request.Request(f'https://www.erdosproblems.com/latex/{n}', headers=UA)
                page = urllib.request.urlopen(req, timeout=40).read().decode('utf8', 'replace')
                open(path, 'w', encoding='utf8').write(clean(page))
                break
            except Exception as exc:  # the site times out under load; back off and retry
                print('retry', n, attempt, exc, file=sys.stderr)
                time.sleep(6 * (attempt + 1))
        time.sleep(args.pause)
    print('statements in', out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('tables').set_defaults(func=tables)
    st = sub.add_parser('statements')
    st.add_argument('--out', default='~/erdos-open-problems/statements')
    st.add_argument('--pause', type=float, default=1.5)
    st.set_defaults(func=statements)
    fm = sub.add_parser('formal')
    fm.add_argument('--repo', required=True, help='path to a clone of google-deepmind/formal-conjectures')
    fm.set_defaults(func=formal)
    args = ap.parse_args()
    args.func(args)


if __name__ == '__main__':
    main()
