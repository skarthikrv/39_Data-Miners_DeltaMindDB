# DeltaMind DB - Database Search Tool Setup Instructions

## Overview

DeltaMind DB is a powerful web-based database search and browsing tool built with Flask and Oracle database connectivity. It provides a modern, user-friendly interface for searching database scripts, viewing database objects, and exploring relationships.

## System Requirements

- **Python**: 3.8 or higher
- **Operating System**: Windows, Linux, or macOS
- **Database**: Oracle Database (for DB Search features)
- **Git**: Optional, for BitBucket integration features

## Installation Steps

### 1. Install Python

If Python is not already installed:
- Download from [python.org](https://www.python.org/downloads/)
- During installation, check "Add Python to PATH"
- Verify installation:
  ```bash
  python --version
  ```

### 2. Install Required Python Packages

Open Command Prompt or Terminal in the `C:\DeltaMind DB` folder and run:

```bash
pip install -r requirements.txt
```

This will install:
- Flask (web framework)
- oracledb (Oracle database driver)
- beautifulsoup4, requests (web scraping)
- colorama (colored terminal output)
- Other dependencies

### 3. Configure Database Connections

Edit `db_config.json` to configure your database connections:

```json
{
  "databases": {
    "local": {
      "name": "Local DB",
      "user": "your_username",
      "password": "your_password",
      "schema": "YOUR_SCHEMA",
      "host": "localhost",
      "port": 1521,
      "service_name": "ORCL",
      "protocol": "tcp"
    }
  },
  "search_paths": {
    "default": {
      "name": "Default Database Folder",
      "path": "C:\\DeltaMind DB"
    }
  }
}
```

**Configuration Options:**

- **user**: Database username
- **password**: Database password
- **schema**: Schema name (usually same as username, e.g., P2K)
- **host**: Database server hostname or IP
- **port**: Database port (1521 for standard Oracle, 2484 for secure)
- **service_name**: Oracle service name
- **protocol**: `tcp` for standard, `tcps` for secure connections

**Adding Multiple Environments:**

You can add multiple database environments (dev, qa, staging, production):

```json
{
  "databases": {
    "local": { ... },
    "qa": { ... },
    "production": { ... }
  }
}
```

### 4. Configure Search Paths

If you want to search in multiple folders, add them to `search_paths`:

```json
"search_paths": {
  "default": {
    "name": "Default Database Folder",
    "path": "C:\\DeltaMind DB"
  },
  "my_scripts": {
    "name": "My Database Scripts",
    "path": "C:\\MyProjects\\DatabaseScripts"
  }
}
```

**Note:** Use double backslashes (`\\`) in Windows paths.

## Running the Application

### Starting the Server

1. Open Command Prompt or Terminal
2. Navigate to the DeltaMind DB folder:
   ```bash
   cd "C:\DeltaMind DB"
   ```
3. Run the application:
   ```bash
   python search_web_app.py
   ```

You should see output like:

```
================================================================================
Loading Database Configuration
================================================================================
[OK] Loaded database configuration from db_config.json
[OK] Found 1 database environment(s):
     - Local DB
[OK] Found 1 search path(s):
     - Default Database Folder: C:\DeltaMind DB
================================================================================

================================================================================
Bitbucket and Database Search Tool - Web Interface
================================================================================
Searching in: C:\DeltaMind DB

Starting web server...
Open your browser and navigate to: http://localhost:5000
================================================================================

NOTE: Debug mode is OFF to ensure configuration reloads properly.
================================================================================
```

### Accessing the Application

Open your web browser and navigate to:

```
http://localhost:5000
```

Or access from another computer on the same network:

```
http://[your-computer-ip]:5000
```

### Stopping the Server

Press `Ctrl+C` in the terminal/command prompt to stop the server.

## Features

### 1. BitBucket Search

- Search for text patterns in files
- View line-by-line matches
- Filter by file type (SQL, procedures, functions, views, triggers)
- Filter by folder
- Export search results
- **BitBucket Integration**: View file URLs, branch info, Jira tickets

### 2. DB Search (Database Objects)

Explore Oracle database objects:

- **Tables**: View columns, constraints, relationships, triggers
- **Views**: View definition SQL, triggers
- **Packages**: View source code, dependencies
- **Procedures**: View source code, dependencies
- **Functions**: View source code, dependencies
- **Triggers**: View source code, status

**Features:**
- Filter by status (Valid/Invalid)
- Search/filter by name
- View dependencies and dependents
- See compilation errors for invalid objects
- Recompile individual objects or all invalid objects
- Entity Relationship Diagram (ERD) visualization

### 3. Database Object Details

Click on any database object to expand and view:

- **For Tables:**
  - Column definitions (name, type, nullable)
  - Constraints (primary keys, unique, foreign keys, check)
  - Relationships (parent/child tables via foreign keys)
  - Triggers associated with the table

- **For Views:**
  - SQL definition
  - Triggers

- **For Packages/Procedures/Functions:**
  - Full source code
  - Dependencies (what it uses)
  - Dependents (what uses it)

- **For Triggers:**
  - Trigger definition
  - Trigger type and event
  - Associated table

### 4. Compilation Error Analysis

For invalid database objects:

- View compilation errors with line numbers
- Get smart suggestions for fixing errors
- Recompile individual objects
- Bulk recompile all invalid objects of a type

### 5. BitBucket Integration

When searching files in a Git repository:

- **BitBucket Button**: Click to view:
  - Project Name
  - Repository
  - Branch
  - File Path
  - Jira Ticket (extracted from branch name)
  - Direct URL to file in BitBucket
  - Copy URL button
  - Open in BitBucket button

## Troubleshooting

### Database Connection Issues

**Error: "Could not connect to database"**

1. **Check db_config.json**:
   - Verify username, password, host, port
   - Ensure schema name matches your username

2. **Network Connectivity**:
   - Ping the database server:
     ```bash
     ping your-db-host
     ```
   - Check if port is accessible (use telnet or specialized tools)

3. **Oracle Client**:
   - Ensure Oracle client is installed (if required)
   - For oracledb in thick mode, Oracle Instant Client is needed

4. **Firewall**:
   - Check if firewall is blocking the database port
   - For corporate networks, may need VPN connection

### Package Installation Issues

**Error: "No module named 'flask'" or similar**

1. Ensure you're using the correct Python:
   ```bash
   python --version
   pip --version
   ```

2. Reinstall requirements:
   ```bash
   pip install -r requirements.txt --force-reinstall
   ```

3. For oracledb installation issues:
   ```bash
   pip install oracledb --upgrade
   ```

### Web Interface Not Loading

**Error: "This site can't be reached"**

1. Check if Flask server is running (look for "Running on http://0.0.0.0:5000")

2. Try different browsers

3. Check if port 5000 is already in use:
   - Windows:
     ```bash
     netstat -ano | findstr :5000
     ```
   - Linux/Mac:
     ```bash
     lsof -i :5000
     ```

4. Change port in `search_web_app.py` (last line):
   ```python
   app.run(debug=False, host='0.0.0.0', port=5001)  # Change to 5001
   ```

## File Structure

```
C:\DeltaMind DB\
├── search_web_app.py           # Main Flask application
├── search_db_scripts.py        # Database script search functionality
├── db_config.json              # Database and search path configuration
├── requirements.txt            # Python dependencies
├── templates/
│   └── search.html            # Web interface HTML/CSS/JavaScript
└── SETUP_INSTRUCTIONS.md      # This file
```

## Configuration Reference

### Database Configuration Options

| Option | Description | Example |
|--------|-------------|---------|
| name | Display name | "Local DB" |
| user | Database username | "p2k" |
| password | Database password | "p2k" |
| schema | Schema to query | "P2K" |
| host | Database server | "localhost" or "db-server.company.com" |
| port | Database port | 1521 (standard), 2484 (secure) |
| service_name | Oracle service | "ORCL", "hrmsdb" |
| protocol | Connection protocol | "tcp" or "tcps" |

### Search Path Configuration

| Option | Description | Example |
|--------|-------------|---------|
| name | Display name | "My Database Scripts" |
| path | Full folder path | "C:\\\\MyProjects\\\\Scripts" |

**Note:** Always use double backslashes in Windows paths within JSON.

## Security Notes

1. **Protect db_config.json**: Contains database passwords in plain text
   - Do not commit to Git
   - Restrict file permissions

2. **Network Security**:
   - Flask runs on 0.0.0.0 (all interfaces) by default
   - For production, use proper authentication
   - Consider using HTTPS

3. **Database Permissions**:
   - Use read-only accounts when possible
   - Grant minimum required privileges

## Advanced Configuration

### Running on Different Port

Edit the last line of `search_web_app.py`:

```python
app.run(debug=False, host='0.0.0.0', port=8080)  # Change port here
```

### Running on Localhost Only

Edit the last line of `search_web_app.py`:

```python
app.run(debug=False, host='127.0.0.1', port=5000)  # Only accessible locally
```

### Enable Debug Mode

**Warning:** Only for development, shows sensitive error information

```python
app.run(debug=True, host='0.0.0.0', port=5000)
```

## Support and Updates

For issues, questions, or feature requests:

1. Check the troubleshooting section above
2. Review Flask and Oracle documentation
3. Check your database configuration
4. Verify network connectivity

## Version Information

- **Application**: DeltaMind DB v1.0
- **Flask**: 3.0.0
- **Python oracledb**: 2.0.0+
- **Oracle Database**: Compatible with 11g, 12c, 19c, 21c

## License

Internal use only. Check with your organization for licensing details.

---

**Last Updated**: December 2024
