#!/usr/bin/env python3
"""
Database Script Search Tool - Web Interface
Flask-based web application for searching database scripts
"""

from flask import Flask, render_template, request, jsonify, send_file
from search_db_scripts import DatabaseScriptSearcher
from bitbucket_search import search_bitbucket_sync
from java_code_search import search_java_code_sync
import os
from datetime import datetime
import json
import subprocess
import re
import requests
from requests.auth import HTTPBasicAuth
import sys

# Try to import Windows Credential Manager (for automatic authentication)
try:
    if sys.platform == 'win32':
        import keyring
        KEYRING_AVAILABLE = True
        print("[INFO] Windows Credential Manager support available")
    else:
        KEYRING_AVAILABLE = False
except ImportError:
    KEYRING_AVAILABLE = False
    print("[INFO] keyring module not available - install with: pip install keyring")

def get_bitbucket_credentials_from_system():
    """
    Try to get Bitbucket credentials from Windows Credential Manager
    Returns tuple (username, password) or (None, None) if not found
    """
    if not KEYRING_AVAILABLE:
        return None, None

    try:
        # Try common Bitbucket credential targets
        targets = [
            'bitbucket.neogov.com',
            'git:https://bitbucket.neogov.com',
            'LegacyGeneric:target=git:https://bitbucket.neogov.com'
        ]

        for target in targets:
            try:
                password = keyring.get_password(target, None)
                if password:
                    # Try to get username from credential
                    username = keyring.get_password(f"{target}:username", None)
                    if username:
                        print(f"[OK] Found Bitbucket credentials in Windows Credential Manager for {target}")
                        return username, password
            except Exception as e:
                continue

        # Try to get from git credential helper
        try:
            result = subprocess.run(
                ['git', 'credential', 'fill'],
                input=f'protocol=https\nhost=bitbucket.neogov.com\n\n',
                capture_output=True,
                text=True,
                timeout=5
            )

            if result.returncode == 0:
                output = result.stdout
                username = None
                password = None

                for line in output.split('\n'):
                    if line.startswith('username='):
                        username = line.split('=', 1)[1].strip()
                    elif line.startswith('password='):
                        password = line.split('=', 1)[1].strip()

                if username and password:
                    print(f"[OK] Retrieved Bitbucket credentials from Git credential helper")
                    return username, password
        except Exception as git_error:
            print(f"[INFO] Could not retrieve credentials from git: {git_error}")

    except Exception as e:
        print(f"[WARN] Error retrieving credentials from system: {e}")

    return None, None

# Try to import Oracle database driver
try:
    import oracledb
    ORACLE_AVAILABLE = True
except ImportError:
    try:
        import cx_Oracle as oracledb
        ORACLE_AVAILABLE = True
    except ImportError:
        ORACLE_AVAILABLE = False
        print("Warning: No Oracle database driver found. Database Objects tab will not work.")
        print("Install with: pip install oracledb")

# Configuration - Dynamically determine the project root
# Use os.path.realpath to resolve any symlinks and get the actual file location
# This is more reliable than __file__ alone, especially with Flask's reloader
if getattr(sys, 'frozen', False):
    # Running as compiled executable
    BASE_PATH = os.path.dirname(sys.executable)
else:
    # Running as normal Python script
    BASE_PATH = os.path.dirname(os.path.realpath(__file__))

# Ensure BASE_PATH is absolute and normalized
BASE_PATH = os.path.abspath(os.path.normpath(BASE_PATH))

# Define template and static directories
TEMPLATE_DIR = os.path.join(BASE_PATH, 'templates')
STATIC_DIR = os.path.join(BASE_PATH, 'static')

# Verify critical directories exist
if not os.path.exists(TEMPLATE_DIR):
    print(f"[ERROR] Template directory not found: {TEMPLATE_DIR}")
    print(f"[ERROR] Please ensure the 'templates' folder exists in: {BASE_PATH}")
    sys.exit(1)

# Initialize Flask app with explicit paths
app = Flask(__name__,
            template_folder=TEMPLATE_DIR,
            static_folder=STATIC_DIR)
app.config['TEMPLATES_AUTO_RELOAD'] = True
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0
app.jinja_env.auto_reload = True
app.jinja_env.cache = {}

# Cache for git info to avoid repeated subprocess calls
_git_info_cache = {}

def get_git_info(repo_path):
    """
    Get Git repository information including remote URL, current branch, and Jira ticket
    Returns dict with: remote_url, branch, jira_ticket, bitbucket_url, jira_url, repo_root
    """
    # Normalize the path for Windows
    repo_path = os.path.normpath(repo_path)

    # Return cached result if available
    if repo_path in _git_info_cache:
        return _git_info_cache[repo_path]

    git_info = {
        'remote_url': None,
        'branch': None,
        'jira_ticket': None,
        'bitbucket_url': None,
        'bitbucket_branch': None,  # Special branch to use for BitBucket URLs (e.g., develop-highline for port 7999)
        'use_port_7999_logic': False,  # Flag to indicate if port 7999 logic should be applied
        'jira_url': None,
        'pr_url': None,
        'repo_root': None
    }

    try:

        # Check if path exists
        if not os.path.exists(repo_path):
            print(f"[WARN] Path does not exist: {repo_path}")
            return git_info

        # Check if path is in a git repository and get the root
        result = subprocess.run(
            ['git', 'rev-parse', '--show-toplevel'],
            cwd=repo_path,
            capture_output=True,
            text=True,
            timeout=5
        )

        if result.returncode != 0:
            print(f"[WARN] Not a git repository or git not found: {repo_path}")
            print(f"[WARN] Git error: {result.stderr}")
            return git_info

        # Store the repository root (normalize path for Windows)
        repo_root = result.stdout.strip()
        git_info['repo_root'] = os.path.normpath(repo_root)

        # Get remote URL
        result = subprocess.run(
            ['git', 'config', '--get', 'remote.origin.url'],
            cwd=repo_path,
            capture_output=True,
            text=True,
            timeout=5
        )

        if result.returncode == 0:
            remote_url = result.stdout.strip()
            git_info['remote_url'] = remote_url

            # Parse BitBucket URL from remote
            # Format: ssh://git@bitbucket.neogov.com:7999/hig/highline.git
            # or https://bitbucket.neogov.com/scm/hig/highline.git
            print(f"[GIT] Remote URL found: {remote_url}")
            # Updated regex to handle port numbers like :7999
            port_match = re.search(r':(\d+)/', remote_url)
            port_number = port_match.group(1) if port_match else None

            match = re.search(r'bitbucket\.neogov\.com(?::\d+)?[:/](?:scm/)?(\w+)/(\w+?)(?:\.git)?$', remote_url, re.IGNORECASE)
            if match:
                project = match.group(1).upper()  # HIG
                repo = match.group(2).lower()      # highline

                # If port is 7999, determine which branch to use for BitBucket URLs
                if port_number == '7999':
                    # Will set bitbucket_branch after we get the current branch
                    git_info['use_port_7999_logic'] = True
                else:
                    git_info['bitbucket_branch'] = None  # Will use current branch
                    git_info['use_port_7999_logic'] = False

                git_info['bitbucket_url'] = f'https://bitbucket.neogov.com/projects/{project}/repos/{repo}/browse'
                git_info['project'] = project
                git_info['repo'] = repo
                print(f"[GIT] BitBucket URL parsed: {git_info['bitbucket_url']}")
                print(f"[GIT] Project: {project}, Repo: {repo}")
            else:
                print(f"[WARN] Remote URL does not match BitBucket pattern: {remote_url}")

        # Get current branch
        result = subprocess.run(
            ['git', 'branch', '--show-current'],
            cwd=repo_path,
            capture_output=True,
            text=True,
            timeout=5
        )

        if result.returncode == 0:
            branch = result.stdout.strip()
            git_info['branch'] = branch

            # Determine bitbucket_branch for port 7999 logic
            if git_info.get('use_port_7999_logic'):
                if branch == 'develop':
                    # If current branch is develop, use develop for BitBucket
                    git_info['bitbucket_branch'] = 'develop'
                    print(f"[GIT] Port 7999 detected with develop branch - using develop for BitBucket")
                else:
                    # If current branch is not develop, use develop-highline for BitBucket
                    git_info['bitbucket_branch'] = 'develop-highline'
                    print(f"[GIT] Port 7999 detected with branch '{branch}' - using develop-highline for BitBucket")

            # Try to extract Jira ticket from branch name
            # Common patterns: CHR-1234, PAY-5678, feature/CHR-1234, bugfix/PAY-5678
            jira_match = re.search(r'([A-Z]+-\d+)', branch)
            if jira_match:
                jira_ticket = jira_match.group(1)
                git_info['jira_ticket'] = jira_ticket
                # Construct Jira URL (adjust to your Jira instance)
                git_info['jira_url'] = f'https://jira.neogov.net/browse/{jira_ticket}'

            # Construct PR URL if we have project, repo and branch
            if git_info.get('project') and git_info.get('repo') and branch:
                project = git_info['project']
                repo = git_info['repo']
                git_info['pr_url'] = f"https://bitbucket.neogov.com/projects/{project}/repos/{repo}/pull-requests?create&sourceBranch=refs/heads/{branch}"

    except Exception as e:
        print(f"[WARN] Error getting git info: {e}")

    # Cache the result for future requests
    _git_info_cache[repo_path] = git_info

    return git_info


def get_pr_info_for_file(file_path, git_info):
    """
    Query Bitbucket API to find PRs that modified a specific file
    Searches through ALL pull requests (MERGED, OPEN, DECLINED) to find the most recent one
    Also gets file author and creation date from commit history
    Returns dict with: pr_id, pr_title, pr_author, pr_url, file_author, file_date
    """
    pr_info = {
        'pr_id': None,
        'pr_title': None,
        'pr_author': None,
        'pr_url': None,
        'file_author': None,
        'file_date': None
    }

    # Check if Bitbucket is configured (skip if placeholder values are still set)
    if not BITBUCKET_CONFIG.get('username') or not BITBUCKET_CONFIG.get('password'):
        print(f"[INFO] Skipping PR lookup - BitBucket credentials not configured")
        return pr_info

    # Skip PR lookup if credentials are still set to placeholder values
    if (BITBUCKET_CONFIG.get('username') == 'Your User Name' or
        BITBUCKET_CONFIG.get('password') == 'Your Password'):
        print(f"[INFO] Skipping PR lookup - BitBucket credentials are placeholder values")
        return pr_info

    # Check if we have git info
    if not git_info.get('project') or not git_info.get('repo'):
        return pr_info

    try:
        project = git_info['project']
        repo = git_info['repo']

        # Use base URL from config, but ensure we use the API endpoint
        config_base_url = BITBUCKET_CONFIG.get('base_url', 'https://bitbucket.neogov.com')
        # Extract the base URL (remove any path after the domain)
        if '/projects/' in config_base_url:
            base_url = config_base_url.split('/projects/')[0]
        else:
            base_url = config_base_url

        # Normalize the file path for matching
        # Convert backslashes to forward slashes
        normalized_file_path = file_path.replace('\\', '/') if file_path else ''

        # Extract just the filename from the path for matching
        file_name = normalized_file_path.split('/')[-1] if normalized_file_path else ''

        if not file_name:
            return pr_info

        # Set up authentication
        auth = HTTPBasicAuth(BITBUCKET_CONFIG['username'], BITBUCKET_CONFIG['password'])

        # Search through ALL PRs (MERGED, OPEN, DECLINED) to find the file
        # Reduced limit to improve performance - only check 25 most recent PRs
        for state in ['ALL']:  # Using 'ALL' to search all states at once
            # Bitbucket REST API endpoint to search for PRs
            api_url = f"{base_url}/rest/api/1.0/projects/{project}/repos/{repo}/pull-requests"

            # Query parameters - search all PRs, ordered by newest first
            params = {
                'state': state,
                'limit': 25,  # Get up to 25 most recent PRs (reduced from 100 for performance)
                'order': 'NEWEST'
            }

            # Make API request
            response = requests.get(api_url, auth=auth, params=params, timeout=15)

            if response.status_code == 200:
                data = response.json()
                prs = data.get('values', [])

                # Search through PRs to find one that modified this file
                for pr in prs:
                    pr_id = pr.get('id')

                    try:
                        # Get the changes for this PR (reduced timeout for performance)
                        changes_url = f"{base_url}/rest/api/1.0/projects/{project}/repos/{repo}/pull-requests/{pr_id}/changes"
                        changes_response = requests.get(changes_url, auth=auth, timeout=5)

                        if changes_response.status_code == 200:
                            changes_data = changes_response.json()
                            changed_files = changes_data.get('values', [])

                            # Check if this file was modified in this PR
                            for change in changed_files:
                                path_info = change.get('path', {})
                                changed_file_path = path_info.get('toString', '')

                                if not changed_file_path:
                                    continue

                                # Normalize the changed file path
                                changed_file_path = changed_file_path.replace('\\', '/')

                                # Extract filename from the changed file path
                                changed_file_name = changed_file_path.split('/')[-1] if changed_file_path else ''

                                # Match by multiple methods (in order of specificity)
                                match_found = False
                                match_reason = ''

                                if file_name and changed_file_name:
                                    # Method 1: Exact path match (most reliable)
                                    if changed_file_path == normalized_file_path:
                                        match_found = True
                                        match_reason = 'Exact path match'

                                    # Method 2: Path ends with match (handles different root directories)
                                    elif normalized_file_path.endswith(changed_file_path) or changed_file_path.endswith(normalized_file_path):
                                        match_found = True
                                        match_reason = 'Path suffix match'

                                    # Method 3: Case-insensitive filename match with same parent folder
                                    elif changed_file_name.lower() == file_name.lower():
                                        # Get parent folders for additional verification
                                        file_parts = normalized_file_path.split('/')
                                        changed_parts = changed_file_path.split('/')

                                        # If both have parent folders, check if they match
                                        if len(file_parts) > 1 and len(changed_parts) > 1:
                                            # Compare the last 2 parts (parent folder + filename)
                                            if len(file_parts) >= 2 and len(changed_parts) >= 2:
                                                if file_parts[-2:] == changed_parts[-2:]:
                                                    match_found = True
                                                    match_reason = 'Filename + parent folder match'
                                                # Try last 3 parts for deeper matching
                                                elif len(file_parts) >= 3 and len(changed_parts) >= 3:
                                                    if file_parts[-3:] == changed_parts[-3:]:
                                                        match_found = True
                                                        match_reason = 'Filename + 2 parent folders match'
                                        else:
                                            # If no parent folders, just match by filename
                                            match_found = True
                                            match_reason = 'Filename only match'

                                    if match_found:
                                        # Found a PR that modified this file!
                                        pr_info['pr_id'] = pr_id
                                        pr_info['pr_title'] = pr.get('title', 'No title')
                                        pr_author = pr.get('author', {}).get('user', {})
                                        pr_info['pr_author'] = pr_author.get('displayName', pr_author.get('name', 'Unknown'))
                                        pr_info['pr_url'] = f"{base_url}/projects/{project}/repos/{repo}/pull-requests/{pr_id}"

                                        pr_state = pr.get('state', 'UNKNOWN')
                                        print(f"[OK] Found PR #{pr_id} ({pr_state}) for file: {file_name}")
                                        return pr_info
                    except Exception as pr_error:
                        # If there's an error with this PR, skip it and continue with the next one
                        print(f"[WARN] Error checking PR #{pr_id}: {pr_error}")
                        continue

            else:
                print(f"[WARN] Bitbucket API returned status {response.status_code} for PR search")

        # Get file author and date from commit history
        try:
            # Use bitbucket_branch if set (for port 7999), otherwise use current branch
            branch = git_info.get('bitbucket_branch') or git_info.get('branch', 'master')

            # Bitbucket API endpoint to get commits for a specific file
            commits_url = f"{base_url}/rest/api/1.0/projects/{project}/repos/{repo}/commits"
            commits_params = {
                'path': file_path,
                'limit': 1,  # Get only the most recent commit
                'until': branch
            }

            commits_response = requests.get(commits_url, auth=auth, params=commits_params, timeout=5)

            if commits_response.status_code == 200:
                commits_data = commits_response.json()
                commits = commits_data.get('values', [])

                if commits:
                    # Get the first (most recent) commit
                    latest_commit = commits[0]

                    # Get author information
                    author_info = latest_commit.get('author', {})
                    pr_info['file_author'] = author_info.get('displayName', author_info.get('name', 'Unknown'))

                    # Get commit date (in milliseconds)
                    commit_timestamp = latest_commit.get('authorTimestamp')
                    if commit_timestamp:
                        # Convert milliseconds to datetime
                        from datetime import datetime
                        commit_date = datetime.fromtimestamp(commit_timestamp / 1000)
                        pr_info['file_date'] = commit_date.strftime('%Y-%m-%d %H:%M:%S')

                    print(f"[OK] File '{file_name}' authored by {pr_info['file_author']} on {pr_info['file_date']}")
            else:
                print(f"[WARN] Could not fetch commit history for file: {file_name} (status {commits_response.status_code})")

        except Exception as commit_error:
            print(f"[WARN] Error fetching commit history for file {file_name}: {commit_error}")

    except requests.exceptions.Timeout:
        print(f"[WARN] Bitbucket API request timed out for file: {file_path}")
    except Exception as e:
        print(f"[WARN] Error querying Bitbucket API for file {file_path}: {e}")

    return pr_info


# Default database configurations (fallback if db_config.json doesn't exist)
# NOTE: All settings should be configured in db_config.json
DEFAULT_DB_CONFIGS = {
    'local': {
        'name': 'Local DB',
        'user': 'p2k',
        'password': 'p2k',
        'schema': 'P2K',
        'host': 'localhost',
        'port': 1521,
        'service_name': 'ORCL',
        'protocol': 'tcp'
    },
    'qa1': {
        'name': 'QA1',
        'user': 'p2k',
        'password': 'p2k',
        'schema': 'P2K',
        'host': 'qa-oracledb02.neogov.net',
        'port': 2484,
        'service_name': 'hrmsdb',
        'protocol': 'tcps'
    }
}

# Load database configurations from db_config.json
DB_CONFIGS = {}
SEARCH_PATHS = {}
BITBUCKET_CONFIG = {}
CONFIG_FILE = os.path.join(BASE_PATH, 'db_config.json')

# Default search paths (fallback)
DEFAULT_SEARCH_PATHS = {
    'default': {
        'name': 'Default Database Folder',
        'path': BASE_PATH
    }
}

print("=" * 80)
print("Loading Database Configuration")
print("=" * 80)

if os.path.exists(CONFIG_FILE):
    try:
        with open(CONFIG_FILE, 'r') as f:
            config_data = json.load(f)

            # Load database configurations
            if 'databases' in config_data:
                DB_CONFIGS = config_data['databases']
                print(f"[OK] Loaded database configuration from db_config.json")
                print(f"[OK] Found {len(DB_CONFIGS)} database environment(s):")
                for env_key, env_config in DB_CONFIGS.items():
                    env_name = env_config.get('name', env_key)
                    print(f"     - {env_name}")
            else:
                print("[WARN] db_config.json exists but has no 'databases' section")
                print("[WARN] Using default configurations")
                DB_CONFIGS = DEFAULT_DB_CONFIGS

            # Load search paths configurations
            if 'search_paths' in config_data:
                SEARCH_PATHS = config_data['search_paths']
                print(f"[OK] Found {len(SEARCH_PATHS)} search path(s):")
                for path_key, path_config in SEARCH_PATHS.items():
                    path_name = path_config.get('name', path_key)
                    path_value = path_config.get('path', '')

                    # Convert relative paths to absolute paths based on project root
                    if not os.path.isabs(path_value):
                        # If it's a relative path, make it absolute relative to BASE_PATH
                        path_value = os.path.abspath(os.path.join(BASE_PATH, path_value))
                        path_config['path'] = path_value

                    print(f"     - {path_name}: {path_value}")
            else:
                print("[WARN] db_config.json has no 'search_paths' section")
                print("[WARN] Using default search path")
                SEARCH_PATHS = DEFAULT_SEARCH_PATHS

            # Load Bitbucket configuration
            if 'bitbucket' in config_data:
                BITBUCKET_CONFIG = config_data['bitbucket']

                # Check if credentials are placeholder values
                is_placeholder = (
                    not BITBUCKET_CONFIG.get('username') or
                    not BITBUCKET_CONFIG.get('password') or
                    BITBUCKET_CONFIG.get('username') == 'Your User Name' or
                    BITBUCKET_CONFIG.get('password') == 'Your Password'
                )

                if is_placeholder:
                    print("[INFO] Bitbucket credentials not configured in db_config.json")
                    print("[INFO] Attempting to retrieve credentials from Windows Credential Manager...")
                    sys_username, sys_password = get_bitbucket_credentials_from_system()

                    if sys_username and sys_password:
                        BITBUCKET_CONFIG['username'] = sys_username
                        BITBUCKET_CONFIG['password'] = sys_password
                        print(f"[OK] Using Bitbucket credentials from system for user: {sys_username}")
                    else:
                        print("[INFO] No system credentials found - PR lookup will be disabled")
                        print("[INFO] To enable PR lookup, either:")
                        print("       1. Configure credentials in db_config.json")
                        print("       2. Ensure Git credentials are stored for bitbucket.neogov.com")
                else:
                    print(f"[OK] Bitbucket API configured for user: {BITBUCKET_CONFIG['username']}")
            else:
                print("[INFO] No Bitbucket configuration found - trying system credentials...")
                BITBUCKET_CONFIG = {'base_url': 'https://bitbucket.neogov.com'}
                sys_username, sys_password = get_bitbucket_credentials_from_system()

                if sys_username and sys_password:
                    BITBUCKET_CONFIG['username'] = sys_username
                    BITBUCKET_CONFIG['password'] = sys_password
                    print(f"[OK] Using Bitbucket credentials from system for user: {sys_username}")
                else:
                    print("[INFO] PR lookup will be disabled")

    except Exception as e:
        print(f"[ERROR] Could not load db_config.json: {e}")
        print("[WARN] Using default configurations")
        DB_CONFIGS = DEFAULT_DB_CONFIGS
        SEARCH_PATHS = DEFAULT_SEARCH_PATHS
else:
    print(f"[WARN] db_config.json not found at: {CONFIG_FILE}")
    print("[WARN] Using default configurations")
    DB_CONFIGS = DEFAULT_DB_CONFIGS
    SEARCH_PATHS = DEFAULT_SEARCH_PATHS

print("=" * 80)


def get_db_connection(db_env='local'):
    """Create and return a database connection for the specified environment"""
    if not ORACLE_AVAILABLE:
        print("Oracle database driver not available")
        return None

    if db_env not in DB_CONFIGS:
        print(f"Unknown database environment: {db_env}")
        return None

    config = DB_CONFIGS[db_env]

    try:
        print(f"\n{'='*60}")
        print(f"Attempting connection to {config['name']} ({db_env})")
        print(f"Host: {config['host']}:{config['port']}")
        print(f"Service: {config['service_name']}")
        print(f"User: {config['user']}")
        print(f"Schema: {config.get('schema', 'P2K')}")
        print(f"Protocol: {config['protocol']}")
        print(f"{'='*60}")

        # For secure connections (tcps), try multiple connection methods
        if config['protocol'] == 'tcps':
            connection = None
            last_error = None

            # Method 1: Try using connection string format
            try:
                print("Method 1: Trying DESCRIPTION format connection string...")
                dsn = f"""(DESCRIPTION=
                    (ADDRESS=(PROTOCOL=tcps)(HOST={config['host']})(PORT={config['port']}))
                    (CONNECT_DATA=(SERVICE_NAME={config['service_name']}))
                    (SECURITY=(SSL_SERVER_CERT_DN=""))
                )"""

                connection = oracledb.connect(
                    user=config['user'],
                    password=config['password'],
                    dsn=dsn
                )
                print("[OK] Method 1 succeeded!")
            except Exception as e1:
                last_error = e1
                print(f"[FAIL] Method 1 failed: {str(e1)}")

                # Method 2: Try with ConnectParams
                try:
                    print("Method 2: Trying with ConnectParams...")
                    dsn = oracledb.makedsn(
                        host=config['host'],
                        port=config['port'],
                        service_name=config['service_name']
                    )

                    connection = oracledb.connect(
                        user=config['user'],
                        password=config['password'],
                        dsn=dsn,
                        params=oracledb.ConnectParams(
                            ssl_server_dn_match=False,
                            ssl_server_cert_dn=""
                        )
                    )
                    print("[OK] Method 2 succeeded!")
                except Exception as e2:
                    last_error = e2
                    print(f"[FAIL] Method 2 failed: {str(e2)}")

                    # Method 3: Try with EasyConnect string
                    try:
                        print("Method 3: Trying EasyConnect format...")
                        dsn = f"{config['host']}:{config['port']}/{config['service_name']}"

                        connection = oracledb.connect(
                            user=config['user'],
                            password=config['password'],
                            dsn=dsn
                        )
                        print("[OK] Method 3 succeeded!")
                    except Exception as e3:
                        last_error = e3
                        print(f"[FAIL] Method 3 failed: {str(e3)}")
                        raise last_error

            if connection:
                print(f"[OK] Successfully connected to {config['name']}")
                return connection

        else:
            # Standard TCP connection
            print("Using standard TCP connection...")
            dsn = oracledb.makedsn(
                host=config['host'],
                port=config['port'],
                service_name=config['service_name']
            )

            connection = oracledb.connect(
                user=config['user'],
                password=config['password'],
                dsn=dsn
            )
            print(f"[OK] Successfully connected to {config['name']}")
            return connection

    except Exception as e:
        error_type = type(e).__name__
        error_msg = str(e)

        print(f"\n{'='*60}")
        print(f"[ERROR] CONNECTION FAILED")
        print(f"Environment: {config['name']} ({db_env})")
        print(f"Error Type: {error_type}")
        print(f"Error Message: {error_msg}")
        print(f"{'='*60}\n")

        # Store detailed error for API response
        if not hasattr(e, 'detailed_message'):
            e.detailed_message = f"{error_type}: {error_msg}"

        return None


@app.route('/')
def index():
    """Render the main search page"""
    return render_template('search.html')


@app.route('/api/search', methods=['POST'])
def search():
    """API endpoint to perform search in local repository"""
    try:
        data = request.json
        search_term = data.get('searchTerm', '').strip()
        search_type = data.get('searchType', 'all')
        folder_filter = data.get('folderFilter', '').strip()
        custom_path = data.get('customPath', '').strip()

        if not search_term:
            return jsonify({
                'success': False,
                'error': 'Search term cannot be empty'
            }), 400

        # Validate that search path is provided for local search
        if not custom_path:
            return jsonify({
                'success': False,
                'error': 'Search location path is required for local repository search'
            }), 400

        # Use custom path
        search_path = custom_path

        # Verify path exists
        if not os.path.exists(search_path):
            return jsonify({
                'success': False,
                'error': f'Search path does not exist: {search_path}'
            }), 400

        # Perform search
        searcher = DatabaseScriptSearcher(search_path)
        folder = folder_filter if folder_filter else None
        searcher.search_patterns(search_term, search_type, folder)

        # Get Git repository information first (cached)
        git_info = get_git_info(search_path)
        repo_root = git_info.get('repo_root')

        # Debug logging for git info
        print(f"[GIT INFO] Search path: {search_path}")
        print(f"[GIT INFO] Repo root: {repo_root}")
        print(f"[GIT INFO] Current Branch: {git_info.get('branch')}")
        print(f"[GIT INFO] BitBucket Branch: {git_info.get('bitbucket_branch')}")
        print(f"[GIT INFO] Jira Ticket: {git_info.get('jira_ticket')}")
        print(f"[GIT INFO] Jira URL: {git_info.get('jira_url')}")

        # Format results
        results = []
        current_file = None
        file_results = []

        for result in searcher.results:
            if result['file'] != current_file:
                if current_file is not None:
                    # Calculate relative path from repo root
                    relative_path = current_file
                    if repo_root:
                        try:
                            relative_path = os.path.relpath(current_file, repo_root)
                            # Convert backslashes to forward slashes for URLs
                            relative_path = relative_path.replace('\\', '/')
                        except ValueError:
                            # If paths are on different drives, use absolute path
                            relative_path = current_file.replace('\\', '/')

                    # Get folder path for local file system link
                    folder_path = os.path.dirname(current_file)

                    results.append({
                        'file': current_file,
                        'relativePath': relative_path,
                        'matches': file_results,
                        'folderPath': folder_path,
                        'source': 'local'
                    })
                current_file = result['file']
                file_results = []

            file_results.append({
                'lineNumber': result['line_number'],
                'lineContent': result['line_content']
            })

        # Add last file
        if current_file is not None:
            # Calculate relative path from repo root
            relative_path = current_file
            if repo_root:
                try:
                    relative_path = os.path.relpath(current_file, repo_root)
                    # Convert backslashes to forward slashes for URLs
                    relative_path = relative_path.replace('\\', '/')
                except ValueError:
                    # If paths are on different drives, use absolute path
                    relative_path = current_file.replace('\\', '/')

            # Get folder path for local file system link
            folder_path = os.path.dirname(current_file)

            results.append({
                'file': current_file,
                'relativePath': relative_path,
                'matches': file_results,
                'folderPath': folder_path,
                'source': 'local'
            })

        total_matches = len(searcher.results)
        total_files = len(results)

        # Log performance info
        print(f"[LOCAL SEARCH COMPLETE] Found {total_matches} matches in {total_files} files")

        return jsonify({
            'success': True,
            'totalMatches': total_matches,
            'filesMatched': total_files,
            'results': results,
            'source': 'local'
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/bitbucket/search', methods=['POST'])
def bitbucket_search():
    """API endpoint to search directly in Bitbucket repository"""
    try:
        data = request.json
        search_term = data.get('searchTerm', '').strip()
        search_mode = data.get('searchMode', 'legacy')  # 'legacy' or 'saas'
        search_type = data.get('searchType', 'all')
        folder_filter = data.get('folderFilter', '').strip()

        if not search_term:
            return jsonify({
                'success': False,
                'error': 'Search term cannot be empty'
            }), 400

        # Determine branch based on search mode
        if search_mode == 'legacy':
            branch = 'develop-highline'
            mode_description = 'Legacy (develop-highline branch)'
        else:  # saas
            branch = 'develop'
            mode_description = 'SaaS (develop branch)'

        # Determine folder path - if folder_filter is provided, search in Database/folder_filter
        if folder_filter:
            folder_path = f'Database/{folder_filter}'
        else:
            folder_path = 'Database'

        print(f"[BITBUCKET SEARCH] Mode: {mode_description}")
        print(f"[BITBUCKET SEARCH] Searching for: {search_term}")
        print(f"[BITBUCKET SEARCH] Branch: {branch}")
        print(f"[BITBUCKET SEARCH] Folder: {folder_path}")

        # Get Bitbucket credentials - always use Windows authentication from bitbucket_search.py
        # Don't rely on db_config.json - let bitbucket_search.py handle credential retrieval
        username = None
        password = None

        # Perform Bitbucket search
        try:
            results = search_bitbucket_sync(
                search_term=search_term,
                branch=branch,
                folder_path=folder_path,
                search_type=search_type,
                username=username,
                password=password
            )

            print(f"[BITBUCKET SEARCH] Found {len(results)} matches")

            # Group results by file and include modified user and PR info
            files_dict = {}
            for result in results:
                file_path = result['file']
                if file_path not in files_dict:
                    files_dict[file_path] = {
                        'file': file_path,
                        'file_url': result.get('file_url', ''),
                        'branch': branch,
                        'modified_by': result.get('modified_by'),
                        'pr_number': result.get('pr_number'),
                        'pr_url': result.get('pr_url'),
                        'matches': []
                    }

                files_dict[file_path]['matches'].append({
                    'lineNumber': result.get('line_number', 0),
                    'lineContent': result.get('line_content', '')
                })

            formatted_results = list(files_dict.values())

            return jsonify({
                'success': True,
                'searchMode': search_mode,
                'branch': branch,
                'modeDescription': mode_description,
                'totalMatches': len(results),
                'filesMatched': len(formatted_results),
                'results': formatted_results,
                'source': 'bitbucket',
                'bitbucketConfigured': True
            })

        except Exception as search_error:
            print(f"[ERROR] Bitbucket search failed: {search_error}")
            import traceback
            traceback.print_exc()
            return jsonify({
                'success': False,
                'error': f'Bitbucket search failed: {str(search_error)}'
            }), 500

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/export', methods=['POST'])
def export():
    """API endpoint to export results"""
    try:
        data = request.json
        search_term = data.get('searchTerm', '').strip()
        search_type = data.get('searchType', 'all')
        folder_filter = data.get('folderFilter', '').strip()
        custom_path = data.get('customPath', BASE_PATH)

        # New parameters for handling Bitbucket results
        source = data.get('source', 'local')
        results_data = data.get('results', [])
        branch = data.get('branch', None)
        search_mode = data.get('searchMode', None)

        if not search_term:
            return jsonify({
                'success': False,
                'error': 'Search term cannot be empty'
            }), 400

        # Create Exports folder under BASE_PATH
        exports_folder = os.path.join(BASE_PATH, 'Exports')

        # Create the Exports folder if it doesn't exist
        if not os.path.exists(exports_folder):
            os.makedirs(exports_folder)

        # Generate filename
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        source_label = f"{search_mode}_" if search_mode else ""
        filename = f"search_results_{source_label}{search_term}_{timestamp}.txt"
        output_path = os.path.join(exports_folder, filename)

        # Check if we're exporting Bitbucket results or need to perform local search
        if source == 'bitbucket' and results_data:
            # Export Bitbucket results directly
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(f"Bitbucket Search Results\n")
                f.write(f"{'=' * 80}\n\n")
                f.write(f"Search Term: {search_term}\n")
                f.write(f"Search Type: {search_type}\n")
                if branch:
                    f.write(f"Branch: {branch}\n")
                if search_mode:
                    f.write(f"Mode: {search_mode}\n")
                if folder_filter:
                    f.write(f"Folder: {folder_filter}\n")
                f.write(f"\nTotal Matches: {sum(len(file_result.get('matches', [])) for file_result in results_data)}\n")
                f.write(f"Files Matched: {len(results_data)}\n")
                f.write(f"\n{'=' * 80}\n\n")

                # Write results grouped by file
                for file_result in results_data:
                    file_path = file_result.get('file', '')
                    file_url = file_result.get('file_url', '')
                    modified_by = file_result.get('modified_by', '')
                    pr_number = file_result.get('pr_number', '')
                    pr_url = file_result.get('pr_url', '')
                    matches = file_result.get('matches', [])

                    f.write(f"\n{'=' * 80}\n")
                    f.write(f"File: {file_path}\n")
                    if file_url:
                        f.write(f"URL: {file_url}\n")
                    if modified_by:
                        f.write(f"Modified By: {modified_by}\n")
                    if pr_number:
                        f.write(f"PR Number: {pr_number}\n")
                    if pr_url:
                        f.write(f"PR URL: {pr_url}\n")
                    f.write(f"{'=' * 80}\n")

                    for match in matches:
                        line_num = match.get('lineNumber', 0)
                        line_content = match.get('lineContent', '')
                        f.write(f"Line {line_num:5d}: {line_content}\n")

            print(f"[EXPORT] Exported {len(results_data)} Bitbucket files to {output_path}")

        else:
            # Perform local search and export
            search_path = custom_path if custom_path else BASE_PATH

            # Verify path exists
            if not os.path.exists(search_path):
                return jsonify({
                    'success': False,
                    'error': f'Search path does not exist: {search_path}'
                }), 400

            # Perform search
            searcher = DatabaseScriptSearcher(search_path)
            folder = folder_filter if folder_filter else None
            searcher.search_patterns(search_term, search_type, folder)

            # Export results
            searcher.export_results(output_path)

            print(f"[EXPORT] Exported {len(searcher.results)} local search results to {output_path}")

        # Open the exported file with the default application
        try:
            os.startfile(output_path)
        except Exception as e:
            print(f"Could not open file automatically: {e}")

        return jsonify({
            'success': True,
            'filename': filename,
            'path': output_path
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/browse/folder', methods=['POST'])
def browse_folder():
    """API endpoint to browse for a folder using tkinter file dialog"""
    try:
        import tkinter as tk
        from tkinter import filedialog

        # Get current path from request
        data = request.get_json() or {}
        initial_dir = data.get('currentPath', BASE_PATH)

        # Normalize path for Windows
        if initial_dir:
            initial_dir = os.path.normpath(initial_dir)

        # Create a root window and hide it
        root = tk.Tk()
        root.withdraw()
        root.attributes('-topmost', True)

        # Open folder selection dialog
        folder_path = filedialog.askdirectory(
            initialdir=initial_dir,
            title='Select Search Folder'
        )

        root.destroy()

        if folder_path:
            return jsonify({
                'success': True,
                'path': folder_path
            })
        else:
            return jsonify({
                'success': False,
                'error': 'No folder selected'
            })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/search/paths', methods=['GET'])
def get_search_paths():
    """API endpoint to get list of available search paths"""
    try:
        paths = []
        for path_key, config in SEARCH_PATHS.items():
            paths.append({
                'key': path_key,
                'name': config['name'],
                'path': config['path']
            })

        return jsonify({
            'success': True,
            'paths': paths
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/environments', methods=['GET'])
def get_environments():
    """API endpoint to get list of available database environments"""
    try:
        environments = []
        for env_key, config in DB_CONFIGS.items():
            environments.append({
                'key': env_key,
                'name': config['name'],
                'host': config['host'],
                'service': config['service_name'],
                'schema': config.get('schema', 'P2K')
            })

        return jsonify({
            'success': True,
            'environments': environments
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/config-debug', methods=['GET'])
def get_config_debug():
    """DEBUG endpoint to see actual configuration in memory"""
    try:
        debug_info = {}
        for env_key, config in DB_CONFIGS.items():
            # Show all config values including passwords (for debugging only)
            debug_info[env_key] = {
                'name': config.get('name', 'unknown'),
                'user': config.get('user', 'unknown'),
                'password': '***' + config.get('password', '')[-3:] if config.get('password') else 'none',
                'host': config.get('host', 'unknown'),
                'port': config.get('port', 'unknown'),
                'service_name': config.get('service_name', 'unknown'),
                'protocol': config.get('protocol', 'unknown'),
                'schema': config.get('schema', 'unknown')
            }

        return jsonify({
            'success': True,
            'config': debug_info,
            'config_file': CONFIG_FILE,
            'config_file_exists': os.path.exists(CONFIG_FILE)
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/tables', methods=['GET'])
def get_tables():
    """API endpoint to get list of database tables (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        # Always use P2K schema for DB Search tab
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Get all tables owned by P2K schema only (excluding ERR$ tables)
        query = """
            SELECT table_name, num_rows,
                   ROUND(num_rows * avg_row_len / 1024 / 1024, 2) as size_mb
            FROM all_tables
            WHERE owner = 'P2K'
              AND table_name NOT LIKE 'ERR$%'
            ORDER BY table_name
        """

        cursor.execute(query)

        tables = []
        for row in cursor:
            tables.append({
                'tableName': row[0],
                'rowCount': row[1] if row[1] else 0,
                'sizeMB': row[2] if row[2] else 0
            })

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'tables': tables,
            'count': len(tables),
            'environment': config.get('name', db_env),
            'schema': schema
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/views', methods=['GET'])
def get_views():
    """API endpoint to get list of database views (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        # Always use P2K schema for DB Search tab
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Get all views owned by P2K schema only (excluding ERR$ views)
        query = """
            SELECT view_name, text_length,
                   0 as size_mb
            FROM all_views
            WHERE owner = 'P2K'
              AND view_name NOT LIKE 'ERR$%'
            ORDER BY view_name
        """

        cursor.execute(query)

        views = []
        for row in cursor:
            views.append({
                'tableName': row[0],  # Using same key for compatibility with frontend
                'rowCount': 0,  # Views don't have row counts
                'sizeMB': 0  # Views don't have sizes
            })

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'tables': views,  # Using same key for compatibility with frontend
            'count': len(views),
            'environment': config.get('name', db_env),
            'schema': schema
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/packages', methods=['GET'])
def get_packages():
    """API endpoint to get list of database packages (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')
        status_filter = request.args.get('status', 'all')  # all, valid, invalid
        print(f"[PACKAGES] Request: db_env={db_env}, status_filter={status_filter}")

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Build query with optional status filter
        query = """
            SELECT object_name, status
            FROM all_objects
            WHERE owner = 'P2K'
              AND object_type = 'PACKAGE'
        """

        if status_filter == 'valid':
            query += " AND status = 'VALID'"
        elif status_filter == 'invalid':
            query += " AND status = 'INVALID'"

        query += " ORDER BY object_name"

        print(f"[PACKAGES] Executing query: {query}")
        cursor.execute(query)

        packages = []
        for row in cursor:
            packages.append({
                'tableName': row[0],
                'status': row[1],
                'rowCount': 0,
                'sizeMB': 0
            })

        print(f"[PACKAGES] Found {len(packages)} packages")
        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'tables': packages,
            'count': len(packages),
            'environment': config.get('name', db_env),
            'schema': schema
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/package_bodies', methods=['GET'])
def get_package_bodies():
    """API endpoint to get list of database package bodies (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')
        status_filter = request.args.get('status', 'all')  # all, valid, invalid
        print(f"[PACKAGE BODIES] Request: db_env={db_env}, status_filter={status_filter}")

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Build query with optional status filter
        query = """
            SELECT object_name, status
            FROM all_objects
            WHERE owner = 'P2K'
              AND object_type = 'PACKAGE BODY'
        """

        if status_filter == 'valid':
            query += " AND status = 'VALID'"
        elif status_filter == 'invalid':
            query += " AND status = 'INVALID'"

        query += " ORDER BY object_name"

        print(f"[PACKAGE BODIES] Executing query: {query}")
        cursor.execute(query)

        package_bodies = []
        for row in cursor:
            package_bodies.append({
                'tableName': row[0],
                'status': row[1],
                'rowCount': 0,
                'sizeMB': 0
            })

        print(f"[PACKAGE BODIES] Found {len(package_bodies)} package bodies")
        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'tables': package_bodies,
            'count': len(package_bodies),
            'environment': config.get('name', db_env),
            'schema': schema
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/procedures', methods=['GET'])
def get_procedures():
    """API endpoint to get list of database procedures (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')
        status_filter = request.args.get('status', 'all')  # all, valid, invalid

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Build query with optional status filter
        query = """
            SELECT object_name, status
            FROM all_objects
            WHERE owner = 'P2K'
              AND object_type = 'PROCEDURE'
        """

        if status_filter == 'valid':
            query += " AND status = 'VALID'"
        elif status_filter == 'invalid':
            query += " AND status = 'INVALID'"

        query += " ORDER BY object_name"

        cursor.execute(query)

        procedures = []
        for row in cursor:
            procedures.append({
                'tableName': row[0],
                'status': row[1],
                'rowCount': 0,
                'sizeMB': 0
            })

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'tables': procedures,
            'count': len(procedures),
            'environment': config.get('name', db_env),
            'schema': schema
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/functions', methods=['GET'])
def get_functions():
    """API endpoint to get list of database functions (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')
        status_filter = request.args.get('status', 'all')  # all, valid, invalid

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Build query with optional status filter
        query = """
            SELECT object_name, status
            FROM all_objects
            WHERE owner = 'P2K'
              AND object_type = 'FUNCTION'
        """

        if status_filter == 'valid':
            query += " AND status = 'VALID'"
        elif status_filter == 'invalid':
            query += " AND status = 'INVALID'"

        query += " ORDER BY object_name"

        cursor.execute(query)

        functions = []
        for row in cursor:
            functions.append({
                'tableName': row[0],
                'status': row[1],
                'rowCount': 0,
                'sizeMB': 0
            })

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'tables': functions,
            'count': len(functions),
            'environment': config.get('name', db_env),
            'schema': schema
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/triggers', methods=['GET'])
def get_all_triggers():
    """API endpoint to get list of all database triggers (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')
        status_filter = request.args.get('status', 'all')  # all, valid, invalid
        print(f"[TRIGGERS] Request: db_env={db_env}, status_filter={status_filter}")

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Build query with optional status filter
        # Use all_objects for compilation status (VALID/INVALID) to be consistent with other objects
        query = """
            SELECT object_name, status
            FROM all_objects
            WHERE owner = 'P2K'
              AND object_type = 'TRIGGER'
              AND object_name NOT LIKE 'ERR$%'
        """

        if status_filter == 'valid':
            query += " AND status = 'VALID'"
        elif status_filter == 'invalid':
            query += " AND status = 'INVALID'"

        query += " ORDER BY object_name"

        print(f"[TRIGGERS] Executing query: {query}")
        cursor.execute(query)

        triggers = []
        for row in cursor:
            triggers.append({
                'tableName': row[0],
                'status': row[1],
                'rowCount': 0,
                'sizeMB': 0
            })

        print(f"[TRIGGERS] Found {len(triggers)} triggers (status filter: {status_filter})")
        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'tables': triggers,
            'count': len(triggers),
            'environment': config.get('name', db_env),
            'schema': schema
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/all', methods=['GET'])
def get_all_objects():
    """API endpoint to get all database objects across all types (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')
        status_filter = request.args.get('status', 'all')  # all, valid, invalid
        print(f"[ALL OBJECTS] Request: db_env={db_env}, status_filter={status_filter}")

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Build query to get all objects (PACKAGE, PACKAGE BODY, PROCEDURE, FUNCTION, TRIGGER, TABLE, VIEW)
        query = """
            SELECT object_name, object_type, status
            FROM all_objects
            WHERE owner = 'P2K'
              AND object_type IN ('PACKAGE', 'PACKAGE BODY', 'PROCEDURE', 'FUNCTION', 'TRIGGER', 'TABLE', 'VIEW')
              AND object_name NOT LIKE 'ERR$%'
        """

        if status_filter == 'valid':
            query += " AND status = 'VALID'"
        elif status_filter == 'invalid':
            query += " AND status = 'INVALID'"

        query += " ORDER BY object_type, object_name"

        print(f"[ALL OBJECTS] Executing query with status filter: {status_filter}")
        cursor.execute(query)

        objects = []
        for row in cursor:
            objects.append({
                'tableName': row[0],
                'objectType': row[1],  # Include object type for display
                'status': row[2],
                'rowCount': 0,
                'sizeMB': 0
            })

        print(f"[ALL OBJECTS] Found {len(objects)} objects (status filter: {status_filter})")
        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'tables': objects,  # Using 'tables' key for compatibility with frontend
            'count': len(objects),
            'environment': config.get('name', db_env),
            'schema': schema
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/table/<table_name>/columns', methods=['GET'])
def get_table_columns(table_name):
    """API endpoint to get columns for a specific table (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        # Always use P2K schema for DB Search tab
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Get column information from P2K schema only
        query = """
            SELECT column_name, data_type, data_length, data_precision,
                   data_scale, nullable, column_id
            FROM all_tab_columns
            WHERE owner = 'P2K' AND table_name = :table_name
            ORDER BY column_id
        """

        cursor.execute(query, {'table_name': table_name.upper()})

        columns = []
        for row in cursor:
            # Format data type
            data_type = row[1]
            if row[3]:  # has precision
                if row[4]:  # has scale
                    data_type = f"{data_type}({row[3]},{row[4]})"
                else:
                    data_type = f"{data_type}({row[3]})"
            elif row[2] and row[1] in ['VARCHAR2', 'CHAR']:
                data_type = f"{data_type}({row[2]})"

            columns.append({
                'columnName': row[0],
                'dataType': data_type,
                'nullable': row[5] == 'Y',
                'columnId': row[6]
            })

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'tableName': table_name,
            'columns': columns,
            'count': len(columns),
            'schema': schema
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/test', methods=['GET'])
def test_connection():
    """API endpoint to test database connection"""
    try:
        db_env = request.args.get('db_env', 'local')

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {DB_CONFIGS.get(db_env, {}).get("name", db_env)}'
            })

        cursor = connection.cursor()
        cursor.execute("SELECT 'Connection successful' FROM DUAL")
        result = cursor.fetchone()

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'message': result[0],
            'environment': DB_CONFIGS.get(db_env, {}).get('name', db_env)
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        })


@app.route('/api/db/table/<table_name>/relationships', methods=['GET'])
def get_table_relationships(table_name):
    """API endpoint to get foreign key relationships for a table (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        # Always use P2K schema for DB Search tab
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Get parent relationships (tables this table references via FK) from P2K schema only
        parent_query = """
            SELECT
                ac.constraint_name,
                ac.table_name as child_table,
                acc.column_name as child_column,
                ac_ref.table_name as parent_table,
                acc_ref.column_name as parent_column
            FROM all_constraints ac
            JOIN all_cons_columns acc ON ac.constraint_name = acc.constraint_name
                AND ac.owner = acc.owner
            JOIN all_constraints ac_ref ON ac.r_constraint_name = ac_ref.constraint_name
                AND ac.r_owner = ac_ref.owner
            JOIN all_cons_columns acc_ref ON ac_ref.constraint_name = acc_ref.constraint_name
                AND ac_ref.owner = acc_ref.owner
                AND acc.position = acc_ref.position
            WHERE ac.constraint_type = 'R'
                AND ac.owner = 'P2K'
                AND ac.table_name = :table_name
            ORDER BY ac.constraint_name, acc.position
        """

        cursor.execute(parent_query, {'table_name': table_name.upper()})

        parents = []
        for row in cursor:
            parents.append({
                'constraintName': row[0],
                'childTable': row[1],
                'childColumn': row[2],
                'parentTable': row[3],
                'parentColumn': row[4]
            })

        # Get child relationships (tables that reference this table via FK) from P2K schema only
        child_query = """
            SELECT
                ac.constraint_name,
                ac.table_name as child_table,
                acc.column_name as child_column,
                ac_ref.table_name as parent_table,
                acc_ref.column_name as parent_column
            FROM all_constraints ac
            JOIN all_cons_columns acc ON ac.constraint_name = acc.constraint_name
                AND ac.owner = acc.owner
            JOIN all_constraints ac_ref ON ac.r_constraint_name = ac_ref.constraint_name
                AND ac.r_owner = ac_ref.owner
            JOIN all_cons_columns acc_ref ON ac_ref.constraint_name = acc_ref.constraint_name
                AND ac_ref.owner = acc_ref.owner
                AND acc.position = acc_ref.position
            WHERE ac.constraint_type = 'R'
                AND ac.owner = 'P2K'
                AND ac_ref.table_name = :table_name
            ORDER BY ac.constraint_name, acc.position
        """

        cursor.execute(child_query, {'table_name': table_name.upper()})

        children = []
        for row in cursor:
            children.append({
                'constraintName': row[0],
                'childTable': row[1],
                'childColumn': row[2],
                'parentTable': row[3],
                'parentColumn': row[4]
            })

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'tableName': table_name,
            'schema': schema,
            'parents': parents,
            'children': children
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/table/<table_name>/constraints', methods=['GET'])
def get_table_constraints(table_name):
    """API endpoint to get constraints for a table (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Get constraints for the table (avoiding LONG datatype in GROUP BY)
        # First, get all constraint-column combinations
        query = """
            SELECT
                c.constraint_name,
                c.constraint_type,
                c.r_constraint_name,
                c.delete_rule,
                c.status,
                cc.column_name,
                cc.position
            FROM all_constraints c
            LEFT JOIN all_cons_columns cc
                ON c.constraint_name = cc.constraint_name
                AND c.owner = cc.owner
            WHERE c.owner = 'P2K'
                AND c.table_name = :table_name
            ORDER BY
                CASE c.constraint_type
                    WHEN 'P' THEN 1
                    WHEN 'U' THEN 2
                    WHEN 'R' THEN 3
                    WHEN 'C' THEN 4
                    ELSE 5
                END,
                c.constraint_name,
                cc.position
        """

        cursor.execute(query, {'table_name': table_name.upper()})

        # Group constraints and their columns
        constraints_dict = {}
        for row in cursor:
            constraint_name = row[0]
            if constraint_name not in constraints_dict:
                constraint_type_map = {
                    'P': 'Primary Key',
                    'U': 'Unique',
                    'R': 'Foreign Key',
                    'C': 'Check'
                }
                constraints_dict[constraint_name] = {
                    'name': constraint_name,
                    'type': constraint_type_map.get(row[1], row[1]),
                    'referencedConstraint': row[2],
                    'deleteRule': row[3],
                    'status': row[4],
                    'columns': []
                }
            if row[5]:  # column_name
                constraints_dict[constraint_name]['columns'].append(row[5])

        # Get search conditions separately (for Check constraints)
        condition_query = """
            SELECT constraint_name, search_condition
            FROM all_constraints
            WHERE owner = 'P2K'
                AND table_name = :table_name
                AND constraint_type = 'C'
        """
        cursor.execute(condition_query, {'table_name': table_name.upper()})

        for row in cursor:
            constraint_name = row[0]
            if constraint_name in constraints_dict:
                constraints_dict[constraint_name]['searchCondition'] = row[1]

        # Convert columns list to comma-separated string
        constraints = []
        for constraint in constraints_dict.values():
            constraint['columns'] = ', '.join(constraint['columns']) if constraint['columns'] else None
            if 'searchCondition' not in constraint:
                constraint['searchCondition'] = None
            constraints.append(constraint)

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'tableName': table_name,
            'schema': schema,
            'constraints': constraints,
            'count': len(constraints)
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/table/<table_name>/triggers', methods=['GET'])
def get_table_triggers(table_name):
    """API endpoint to get triggers for a table (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Get triggers for the table
        query = """
            SELECT
                trigger_name,
                trigger_type,
                triggering_event,
                status,
                trigger_body
            FROM all_triggers
            WHERE owner = 'P2K'
                AND table_name = :table_name
                AND trigger_name NOT LIKE 'ERR$%'
            ORDER BY trigger_name
        """

        cursor.execute(query, {'table_name': table_name.upper()})

        triggers = []
        for row in cursor:
            triggers.append({
                'name': row[0],
                'type': row[1],
                'event': row[2],
                'status': row[3],
                'body': row[4]
            })

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'tableName': table_name,
            'schema': schema,
            'triggers': triggers,
            'count': len(triggers)
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/view/<view_name>/triggers', methods=['GET'])
def get_view_triggers(view_name):
    """API endpoint to get triggers for a view (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Get triggers for the view (using same query as tables)
        query = """
            SELECT
                trigger_name,
                trigger_type,
                triggering_event,
                status,
                trigger_body
            FROM all_triggers
            WHERE owner = 'P2K'
                AND table_name = :view_name
                AND trigger_name NOT LIKE 'ERR$%'
            ORDER BY trigger_name
        """

        cursor.execute(query, {'view_name': view_name.upper()})

        triggers = []
        for row in cursor:
            triggers.append({
                'name': row[0],
                'type': row[1],
                'event': row[2],
                'status': row[3],
                'body': row[4]
            })

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'viewName': view_name,
            'schema': schema,
            'triggers': triggers,
            'count': len(triggers)
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/view/<view_name>/sql', methods=['GET'])
def get_view_sql(view_name):
    """API endpoint to get SQL definition for a view (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Get view SQL definition
        query = """
            SELECT text
            FROM all_views
            WHERE owner = 'P2K'
                AND view_name = :view_name
        """

        cursor.execute(query, {'view_name': view_name.upper()})

        result = cursor.fetchone()
        sql_text = result[0] if result else None

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'viewName': view_name,
            'schema': schema,
            'sql': sql_text
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/packages/<object_name>/sql', methods=['GET'])
def get_package_sql(object_name):
    """API endpoint to get SQL definition for a package (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Get package specification
        spec_query = """
            SELECT text
            FROM all_source
            WHERE owner = 'P2K'
                AND name = :object_name
                AND type = 'PACKAGE'
            ORDER BY line
        """

        cursor.execute(spec_query, {'object_name': object_name.upper()})

        spec_lines = []
        for row in cursor:
            spec_lines.append(row[0])

        # Get package body
        body_query = """
            SELECT text
            FROM all_source
            WHERE owner = 'P2K'
                AND name = :object_name
                AND type = 'PACKAGE BODY'
            ORDER BY line
        """

        cursor.execute(body_query, {'object_name': object_name.upper()})

        body_lines = []
        for row in cursor:
            body_lines.append(row[0])

        # Combine spec and body with clear separation
        sql_parts = []
        if spec_lines:
            sql_parts.append(''.join(spec_lines))
        if body_lines:
            sql_parts.append(''.join(body_lines))

        sql_text = '\n\n'.join(sql_parts) if sql_parts else None

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'objectName': object_name,
            'schema': schema,
            'sql': sql_text
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/procedures/<object_name>/sql', methods=['GET'])
def get_procedure_sql(object_name):
    """API endpoint to get SQL definition for a procedure (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        query = """
            SELECT text
            FROM all_source
            WHERE owner = 'P2K'
                AND name = :object_name
                AND type = 'PROCEDURE'
            ORDER BY line
        """

        cursor.execute(query, {'object_name': object_name.upper()})

        sql_lines = []
        for row in cursor:
            sql_lines.append(row[0])

        sql_text = ''.join(sql_lines) if sql_lines else None

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'objectName': object_name,
            'schema': schema,
            'sql': sql_text
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/functions/<object_name>/sql', methods=['GET'])
def get_function_sql(object_name):
    """API endpoint to get SQL definition for a function (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        query = """
            SELECT text
            FROM all_source
            WHERE owner = 'P2K'
                AND name = :object_name
                AND type = 'FUNCTION'
            ORDER BY line
        """

        cursor.execute(query, {'object_name': object_name.upper()})

        sql_lines = []
        for row in cursor:
            sql_lines.append(row[0])

        sql_text = ''.join(sql_lines) if sql_lines else None

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'objectName': object_name,
            'schema': schema,
            'sql': sql_text
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/triggers/<object_name>/sql', methods=['GET'])
def get_trigger_sql(object_name):
    """API endpoint to get SQL definition for a trigger (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        query = """
            SELECT trigger_type, triggering_event, table_name, trigger_body
            FROM all_triggers
            WHERE owner = 'P2K'
                AND trigger_name = :object_name
        """

        cursor.execute(query, {'object_name': object_name.upper()})

        result = cursor.fetchone()
        if result:
            sql_text = f"-- Trigger: {object_name}\n"
            sql_text += f"-- Type: {result[0]}\n"
            sql_text += f"-- Event: {result[1]}\n"
            sql_text += f"-- Table: {result[2]}\n\n"
            sql_text += result[3] if result[3] else ''
        else:
            sql_text = None

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'objectName': object_name,
            'schema': schema,
            'sql': sql_text
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/object/<object_name>/dependencies', methods=['GET'])
def get_object_dependencies(object_name):
    """API endpoint to get dependencies for an object (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')
        object_type = request.args.get('object_type', 'TABLE')

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Get dependencies (what this object depends on)
        query = """
            SELECT DISTINCT
                referenced_owner,
                referenced_name,
                referenced_type,
                referenced_link_name,
                dependency_type
            FROM all_dependencies
            WHERE owner = 'P2K'
                AND name = :object_name
                AND type = :object_type
            ORDER BY referenced_type, referenced_name
        """

        cursor.execute(query, {
            'object_name': object_name.upper(),
            'object_type': object_type.upper()
        })

        dependencies = []
        for row in cursor:
            dependencies.append({
                'referencedOwner': row[0],
                'referencedName': row[1],
                'referencedType': row[2],
                'referencedLink': row[3],
                'dependencyType': row[4]
            })

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'objectName': object_name,
            'objectType': object_type,
            'schema': schema,
            'dependencies': dependencies,
            'count': len(dependencies)
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/object/<object_name>/dependents', methods=['GET'])
def get_object_dependents(object_name):
    """API endpoint to get dependents for an object (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')
        object_type = request.args.get('object_type', 'TABLE')

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Get dependents (what objects depend on this object)
        query = """
            SELECT DISTINCT
                owner,
                name,
                type,
                dependency_type
            FROM all_dependencies
            WHERE referenced_owner = 'P2K'
                AND referenced_name = :object_name
                AND referenced_type = :object_type
            ORDER BY type, name
        """

        cursor.execute(query, {
            'object_name': object_name.upper(),
            'object_type': object_type.upper()
        })

        dependents = []
        for row in cursor:
            dependents.append({
                'owner': row[0],
                'name': row[1],
                'type': row[2],
                'dependencyType': row[3]
            })

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'objectName': object_name,
            'objectType': object_type,
            'schema': schema,
            'dependents': dependents,
            'count': len(dependents)
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


def get_error_suggestions(error_text):
    """Generate helpful suggestions based on error text"""
    error_lower = error_text.lower()
    suggestions = []

    if 'identifier' in error_lower and 'must be declared' in error_lower:
        suggestions.append("Verify that the referenced object/variable is declared and spelled correctly")
        suggestions.append("Check if the object exists in the database schema")
        suggestions.append("Ensure proper scope - the identifier must be declared before use")
    elif 'table or view does not exist' in error_lower:
        suggestions.append("Verify the table/view name is correct and exists in the database")
        suggestions.append("Check if you need to prefix with schema name (e.g., P2K.table_name)")
        suggestions.append("Ensure you have proper privileges to access the table/view")
    elif 'invalid datatype' in error_lower or 'wrong number or types of arguments' in error_lower:
        suggestions.append("Check the datatype definitions match between declaration and usage")
        suggestions.append("Verify function/procedure parameter types match the call")
        suggestions.append("Review the data type compatibility")
    elif 'column' in error_lower and 'invalid' in error_lower:
        suggestions.append("Verify the column name exists in the referenced table")
        suggestions.append("Check for typos in the column name")
        suggestions.append("Ensure the table structure hasn't changed")
    elif 'insufficient privileges' in error_lower or 'access denied' in error_lower:
        suggestions.append("Request necessary privileges from your DBA")
        suggestions.append("Check if grants are needed for referenced objects")
        suggestions.append("Verify your user has appropriate permissions")
    elif 'unique constraint' in error_lower or 'primary key' in error_lower:
        suggestions.append("Check for duplicate values in unique/primary key columns")
        suggestions.append("Verify constraint definitions are correct")
    elif 'invalid identifier' in error_lower:
        suggestions.append("Check for reserved words used as identifiers")
        suggestions.append("Verify spelling and case sensitivity")
        suggestions.append("Try using double quotes around the identifier if needed")
    elif 'not enough values' in error_lower or 'too many values' in error_lower:
        suggestions.append("Check that INSERT statement column count matches values count")
        suggestions.append("Verify the number of columns in the target table")
    elif 'cannot insert null' in error_lower or 'null value' in error_lower:
        suggestions.append("Provide a value for NOT NULL columns")
        suggestions.append("Check if a default value should be defined")
    elif 'syntax error' in error_lower or 'missing' in error_lower:
        suggestions.append("Review SQL syntax for typos or missing keywords")
        suggestions.append("Check for missing semicolons or proper statement termination")
        suggestions.append("Verify proper use of quotes and delimiters")
    else:
        suggestions.append("Review the error message carefully for specific details")
        suggestions.append("Check Oracle documentation for this error code")
        suggestions.append("Verify the object definition and dependencies")

    return suggestions


@app.route('/api/db/object/<object_name>/errors', methods=['GET'])
def get_object_errors(object_name):
    """API endpoint to recompile and get compilation errors for an invalid object (P2K schema only)"""
    try:
        db_env = request.args.get('db_env', 'local')
        object_type = request.args.get('object_type', 'PACKAGE')

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Step 1: Attempt to recompile the object
        compile_command = None
        compile_attempted = False
        compile_error = None

        try:
            if object_type == 'PACKAGE':
                # For packages, compile both spec and body
                compile_command = f"ALTER PACKAGE {schema}.{object_name.upper()} COMPILE"
                print(f"[COMPILE] Attempting: {compile_command}")
                cursor.execute(compile_command)

                # Also compile the body
                compile_command_body = f"ALTER PACKAGE {schema}.{object_name.upper()} COMPILE BODY"
                print(f"[COMPILE] Attempting: {compile_command_body}")
                cursor.execute(compile_command_body)
                compile_attempted = True
            elif object_type == 'PROCEDURE':
                compile_command = f"ALTER PROCEDURE {schema}.{object_name.upper()} COMPILE"
                print(f"[COMPILE] Attempting: {compile_command}")
                cursor.execute(compile_command)
                compile_attempted = True
            elif object_type == 'FUNCTION':
                compile_command = f"ALTER FUNCTION {schema}.{object_name.upper()} COMPILE"
                print(f"[COMPILE] Attempting: {compile_command}")
                cursor.execute(compile_command)
                compile_attempted = True
            elif object_type == 'TRIGGER':
                compile_command = f"ALTER TRIGGER {schema}.{object_name.upper()} COMPILE"
                print(f"[COMPILE] Attempting: {compile_command}")
                cursor.execute(compile_command)
                compile_attempted = True

            print(f"[COMPILE] Compilation command executed successfully")
        except Exception as compile_exc:
            compile_error = str(compile_exc)
            print(f"[COMPILE] Compilation resulted in errors: {compile_error}")

        # Step 2: Check the new status after compilation
        status_query = """
            SELECT status
            FROM all_objects
            WHERE owner = 'P2K'
                AND object_name = :object_name
                AND object_type = :object_type
        """

        cursor.execute(status_query, {
            'object_name': object_name.upper(),
            'object_type': object_type.upper()
        })

        status_row = cursor.fetchone()
        new_status = status_row[0] if status_row else 'UNKNOWN'
        print(f"[COMPILE] New status: {new_status}")

        # Step 3: Get compilation errors from ALL_ERRORS view
        errors_query = """
            SELECT
                line,
                position,
                text,
                attribute,
                message_number,
                sequence
            FROM all_errors
            WHERE owner = 'P2K'
                AND name = :object_name
                AND type = :object_type
            ORDER BY sequence
        """

        cursor.execute(errors_query, {
            'object_name': object_name.upper(),
            'object_type': object_type.upper()
        })

        errors = []
        for row in cursor:
            error_text = row[2]
            suggestions = get_error_suggestions(error_text)

            errors.append({
                'line': row[0],
                'position': row[1],
                'text': error_text,
                'attribute': row[3],
                'messageNumber': row[4],
                'sequence': row[5],
                'suggestions': suggestions
            })

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'objectName': object_name,
            'objectType': object_type,
            'schema': schema,
            'compileAttempted': compile_attempted,
            'compileCommand': compile_command,
            'compileError': compile_error,
            'statusAfterCompile': new_status,
            'errors': errors,
            'count': len(errors)
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/java-usage/<object_name>', methods=['GET'])
def get_java_usage(object_name):
    """API endpoint to find Java code references to a database object"""
    try:
        db_env = request.args.get('db_env', 'local')
        object_type = request.args.get('object_type', 'PACKAGE')

        print(f"[JAVA USAGE] Searching for {object_name} ({object_type}) in {db_env}")

        # Check if Bitbucket is configured - try to get credentials from system if needed
        username = BITBUCKET_CONFIG.get('username')
        password = BITBUCKET_CONFIG.get('password')

        # If credentials are not set or are placeholder values, try to get from system
        if (not username or not password or
            username == 'Your User Name' or password == 'Your Password'):
            print("[JAVA USAGE] Credentials not configured, attempting to retrieve from system...")
            sys_username, sys_password = get_bitbucket_credentials_from_system()
            if sys_username and sys_password:
                username = sys_username
                password = sys_password
                print(f"[OK] Retrieved credentials from system for user: {username}")
            else:
                return jsonify({
                    'success': False,
                    'error': 'Bitbucket credentials not configured. Please update db_config.json or ensure Git credentials are stored.',
                    'notConfigured': True
                }), 200

        # Perform Java code search
        try:
            results = search_java_code_sync(
                object_name=object_name.upper(),
                object_type=object_type.upper(),
                db_env=db_env,
                username=username,
                password=password
            )

            print(f"[JAVA USAGE] Found {len(results)} Java references")

            # Group results by file for better display
            files_dict = {}
            for result in results:
                file_path = result['file']
                if file_path not in files_dict:
                    files_dict[file_path] = {
                        'file': file_path,
                        'file_url': result.get('file_url', ''),
                        'class_name': result.get('class_name', 'Unknown'),
                        'branch': result.get('branch', ''),
                        'references': []
                    }

                files_dict[file_path]['references'].append({
                    'method_name': result.get('method_name', 'Unknown'),
                    'line_number': result.get('line_number', 0),
                    'line_content': result.get('line_content', '')
                })

            formatted_results = list(files_dict.values())

            return jsonify({
                'success': True,
                'objectName': object_name,
                'objectType': object_type,
                'dbEnv': db_env,
                'totalReferences': len(results),
                'filesMatched': len(formatted_results),
                'results': formatted_results
            })

        except Exception as search_error:
            print(f"[ERROR] Java usage search failed: {search_error}")
            import traceback
            traceback.print_exc()
            return jsonify({
                'success': False,
                'error': f'Java usage search failed: {str(search_error)}'
            }), 500

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/db/recompile-all', methods=['POST'])
def recompile_all_invalid():
    """API endpoint to recompile all invalid objects of a specific type (P2K schema only)"""
    try:
        data = request.json
        db_env = data.get('db_env', 'local')
        object_type = data.get('object_type', 'PACKAGE')

        if db_env not in DB_CONFIGS:
            return jsonify({
                'success': False,
                'error': f'Unknown database environment: {db_env}'
            }), 400

        config = DB_CONFIGS[db_env]
        schema = 'P2K'

        connection = get_db_connection(db_env)
        if not connection:
            return jsonify({
                'success': False,
                'error': f'Could not connect to database: {config.get("name", db_env)}'
            }), 500

        cursor = connection.cursor()

        # Step 1: Get all invalid objects of this type
        invalid_query = """
            SELECT object_name
            FROM all_objects
            WHERE owner = 'P2K'
                AND object_type = :object_type
                AND status = 'INVALID'
            ORDER BY object_name
        """

        cursor.execute(invalid_query, {'object_type': object_type.upper()})

        invalid_objects = []
        for row in cursor:
            invalid_objects.append(row[0])

        print(f"[RECOMPILE ALL] Found {len(invalid_objects)} invalid {object_type}(s)")

        if len(invalid_objects) == 0:
            cursor.close()
            connection.close()
            return jsonify({
                'success': True,
                'message': f'No invalid {object_type.lower()}s found',
                'totalObjects': 0,
                'results': []
            })

        # Step 2: Attempt to recompile each invalid object
        results = []
        successful_count = 0
        failed_count = 0

        for object_name in invalid_objects:
            result = {
                'objectName': object_name,
                'objectType': object_type,
                'compileAttempted': False,
                'compileSuccess': False,
                'compileError': None,
                'statusBefore': 'INVALID',
                'statusAfter': 'INVALID',
                'errorCount': 0,
                'errors': []
            }

            try:
                # Compile the object
                compile_command = None
                if object_type == 'PACKAGE':
                    compile_command = f"ALTER PACKAGE {schema}.{object_name} COMPILE"
                    cursor.execute(compile_command)
                    # Also compile the body
                    cursor.execute(f"ALTER PACKAGE {schema}.{object_name} COMPILE BODY")
                elif object_type == 'PROCEDURE':
                    compile_command = f"ALTER PROCEDURE {schema}.{object_name} COMPILE"
                    cursor.execute(compile_command)
                elif object_type == 'FUNCTION':
                    compile_command = f"ALTER FUNCTION {schema}.{object_name} COMPILE"
                    cursor.execute(compile_command)
                elif object_type == 'TRIGGER':
                    compile_command = f"ALTER TRIGGER {schema}.{object_name} COMPILE"
                    cursor.execute(compile_command)

                result['compileAttempted'] = True
                result['compileCommand'] = compile_command

                # Check the new status
                status_query = """
                    SELECT status
                    FROM all_objects
                    WHERE owner = 'P2K'
                        AND object_name = :object_name
                        AND object_type = :object_type
                """
                cursor.execute(status_query, {
                    'object_name': object_name,
                    'object_type': object_type.upper()
                })
                status_row = cursor.fetchone()
                new_status = status_row[0] if status_row else 'UNKNOWN'
                result['statusAfter'] = new_status

                # Check for remaining errors
                errors_query = """
                    SELECT line, position, text, sequence
                    FROM all_errors
                    WHERE owner = 'P2K'
                        AND name = :object_name
                        AND type = :object_type
                    ORDER BY sequence
                """
                cursor.execute(errors_query, {
                    'object_name': object_name,
                    'object_type': object_type.upper()
                })

                errors = []
                for err_row in cursor:
                    errors.append({
                        'line': err_row[0],
                        'position': err_row[1],
                        'text': err_row[2],
                        'sequence': err_row[3]
                    })

                result['errors'] = errors
                result['errorCount'] = len(errors)

                if new_status == 'VALID':
                    result['compileSuccess'] = True
                    successful_count += 1
                    print(f"[RECOMPILE ALL] ✓ {object_name} - SUCCESS (VALID)")
                else:
                    failed_count += 1
                    print(f"[RECOMPILE ALL] ✗ {object_name} - FAILED (still INVALID, {len(errors)} errors)")

            except Exception as compile_exc:
                result['compileError'] = str(compile_exc)
                result['compileAttempted'] = True
                failed_count += 1
                print(f"[RECOMPILE ALL] ✗ {object_name} - ERROR: {str(compile_exc)}")

            results.append(result)

        cursor.close()
        connection.close()

        return jsonify({
            'success': True,
            'totalObjects': len(invalid_objects),
            'successfulCount': successful_count,
            'failedCount': failed_count,
            'objectType': object_type,
            'results': results
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


if __name__ == '__main__':
    print("=" * 80)
    print("Bitbucket and Database Search Tool - Web Interface")
    print("=" * 80)
    print(f"Searching in: {BASE_PATH}")
    print("\nStarting web server...")
    print("Open your browser and navigate to: http://localhost:5001")
    print("=" * 80)
    print("\nNOTE: Debug mode is OFF to ensure configuration reloads properly.")
    print("To enable debug mode, change debug=False to debug=True in search_web_app.py")
    print("=" * 80)
    app.run(debug=True, host='0.0.0.0', port=5001)
