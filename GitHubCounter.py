#!/usr/bin/env python3
# GitHubCounter.py
# Windows friendly. No external Python deps.

import os
import sys
import json
import shutil
import subprocess
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
from datetime import datetime

HERE = Path(__file__).resolve().parent
REPOS_DIR = HERE / "Repos"
COUNT_FILE = HERE / "count.txt"
ENV_FILE = HERE / ".env"

HLINE = "---------------------------------------------------------------------------------"

def echo(msg: str):
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}")

def load_env(path: Path) -> dict:
    env = {}
    if not path.exists():
        return env
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip("'").strip('"')
        env[k] = v
        os.environ[k] = v
    return env

def require_tools():
    # Allow overrides from .env
    git = os.environ.get("GIT_EXE", "git")
    cloc = os.environ.get("CLOC_EXE", "cloc")

    # Verify git
    try:
        subprocess.run([git, "--version"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        raise RuntimeError("Git not found in PATH. Install Git or set GIT_EXE in .env") from e

    # Verify cloc
    try:
        subprocess.run([cloc, "--version"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        raise RuntimeError("cloc not found in PATH. Install cloc or set CLOC_EXE in .env") from e

    return git, cloc

def get_required_env(env: dict, key: str) -> str:
    val = env.get(key) or os.environ.get(key)
    if not val:
        raise RuntimeError(f"Missing {key} in .env")
    return val

def github_api_json(url: str, token: str) -> list:
    req = Request(url, headers={
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "GitHubCounter"
    })
    try:
        with urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except HTTPError as e:
        raise RuntimeError(f"GitHub API HTTP error {e.code} on {url}") from e
    except URLError as e:
        raise RuntimeError(f"GitHub API network error on {url}") from e

def list_owner_repos(username: str, token: str) -> list:
    # Use authenticated view of repos the user owns. Paginate by 100.
    repos = []
    page = 1
    while True:
        url = f"https://api.github.com/user/repos?per_page=100&type=owner&page={page}"
        data = github_api_json(url, token)
        if not data:
            break
        for r in data:
            owner = (r.get("owner", {}) or {}).get("login", "")
            if owner.lower() == username.lower():
                repos.append({
                    "name": r.get("name"),
                    "owner": owner,
                    "private": bool(r.get("private")),
                    "default_branch": r.get("default_branch"),
                })
        page += 1
    return repos

def safe_clone_url(owner: str, repo: str, username: str, token: str) -> str:
    # Use token auth over HTTPS. Username included. Avoid printing this.
    # PATs are usually safe chars, but avoid logging the URL.
    return f"https://{username}:{token}@github.com/{owner}/{repo}.git"

def clone_repos(git: str, repos_meta: list, base_dir: Path, username: str, token: str):
    base_dir.mkdir(parents=True, exist_ok=True)
    for i, meta in enumerate(repos_meta, 1):
        name = meta["name"]
        owner = meta["owner"]
        dest = base_dir / name
        if dest.exists():
            # Clean any leftovers
            if dest.is_dir():
                shutil.rmtree(dest, ignore_errors=True)
            else:
                dest.unlink(missing_ok=True)
        echo(f"Cloning {owner}/{name} ({i} of {len(repos_meta)})")
        remote = safe_clone_url(owner, name, username, token)
        try:
            # Shallow clone to speed things up
            subprocess.run([git, "clone", "--depth", "1", remote, str(dest)],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError:
            echo(f"Clone failed for {owner}/{name}. Skipping.")
            # Continue to next repo

def run_cloc(cloc: str, target_dir: Path) -> str:
    echo("Running cloc on Repos")
    try:
        proc = subprocess.run([cloc, str(target_dir)], check=True, capture_output=True, text=True, encoding="utf-8", errors="ignore")
        return proc.stdout
    except subprocess.CalledProcessError as e:
        # Still capture stdout if any
        out = e.stdout or ""
        err = e.stderr or ""
        raise RuntimeError(f"cloc failed. stderr: {err.strip()}") from e

def extract_between_hlines(text: str) -> str:
    lines = text.splitlines()
    idxs = [i for i, ln in enumerate(lines) if ln.strip() == HLINE]
    if len(idxs) >= 2:
        first = idxs[0]
        last = idxs[-1]
        chunk = lines[first+1:last]
        # Trim leading and trailing blank lines
        while chunk and not chunk[0].strip():
            chunk = chunk[1:]
        while chunk and not chunk[-1].strip():
            chunk = chunk[:-1]
        return "\n".join(chunk) + ("\n" if chunk else "")
    # Fallback if pattern not found
    return text

def write_count_file(content: str):
    if not COUNT_FILE.exists():
        COUNT_FILE.touch()
    COUNT_FILE.write_text(content, encoding="utf-8")
    echo(f"Wrote {COUNT_FILE.name}")

def wipe_dir_contents(path: Path):
    if not path.exists():
        return
    echo("Cleaning Repos folder")
    for entry in path.iterdir():
        try:
            if entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink(missing_ok=True)
        except Exception:
            pass  # best effort

def main():
    echo("GitHubCounter start")
    env = load_env(ENV_FILE)
    username = get_required_env(env, "GITHUB_USERNAME")
    token = get_required_env(env, "GITHUB_TOKEN")

    git, cloc = require_tools()

    REPOS_DIR.mkdir(parents=True, exist_ok=True)

    # List repos owned by the user
    echo(f"Listing repos for {username}")
    repos = list_owner_repos(username=username, token=token)
    echo(f"Found {len(repos)} repo(s) owned by {username}")

    # Clone
    clone_repos(git, repos, REPOS_DIR, username, token)

    # cloc
    try:
        cloc_out = run_cloc(cloc, REPOS_DIR)
    except RuntimeError as e:
        cloc_out = f"Error running cloc: {e}\n"

    # Extract table chunk
    chunk = extract_between_hlines(cloc_out)
    write_count_file(chunk)

    # Cleanup Repos contents
    wipe_dir_contents(REPOS_DIR)

    echo("GitHubCounter done")

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        echo(f"Fatal error: {e}")
        # Try to write error to count.txt too
        try:
            write_count_file(f"Error: {e}\n")
        except Exception:
            pass
        sys.exit(1)
