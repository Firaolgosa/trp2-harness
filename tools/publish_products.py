"""Publish the product repositories the harness built.  python tools/publish_products.py <prefix> <remote-url>

Pushes every product repo under <workspace>/products whose name starts with <prefix> to <remote-url>:
each to its own branch `runs/<product_id>`, and the most recently built one also to `main`. So every
commit listed in RELEASES.md for those products exists in the published repository.
Example: python tools/publish_products.py halden-trail https://github.com/<owner>/trp2-halden-trail.git
"""
import os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def main(prefix, remote, data=os.path.join(ROOT, "data")):
    ws = os.path.join(data, "workspace", "products")
    repos = sorted((os.path.join(ws, n) for n in os.listdir(ws) if n.startswith(prefix)
                    and os.path.isdir(os.path.join(ws, n, ".git"))), key=lambda p: os.path.getmtime(os.path.join(p, ".git")))
    if not repos:
        sys.exit(f"no product repos starting with {prefix!r} in {ws}")
    for i, repo in enumerate(repos):
        name = os.path.basename(repo)
        refs = [f"HEAD:refs/heads/runs/{name}"] + (["HEAD:refs/heads/main"] if i == len(repos) - 1 else [])
        git(repo, "push", "--force", remote, *refs)
        print(f"pushed {name} ({git(repo, 'rev-parse', '--short', 'HEAD')}) -> {', '.join(r.split('/')[-1] if 'main' in r else r.split(':')[1] for r in refs)}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
