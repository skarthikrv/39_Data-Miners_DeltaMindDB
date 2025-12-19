# DeltaMind DB - Database Search Tool

A powerful web-based database search and browsing tool for Oracle databases.

## Quick Start

### First-Time Setup

1. **Install Python 3.8+** (if not installed)
   - Download from [python.org](https://www.python.org/downloads/)

2. **Install Dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure Database** (edit `db_config.json`)
   - Update username, password, host, port
   - Update schema name
   - Add multiple environments if needed

### Running the Application

**Windows:**
```bash
Double-click: start_deltamind_db.bat
```

**Or manually:**
```bash
python search_web_app.py
```

**Then open:** http://localhost:5000

## Features

### BitBucket Search
- Search text in files
- View matches with line numbers
- Export results
- BitBucket integration (repository links, Jira tickets)
- Manual search trigger (no auto-search on Enter key)

### DB Search
- Browse database objects (Tables, Views, Packages, **Package Bodies**, Procedures, Functions, Triggers)
- View object definitions and source code
- Explore dependencies and relationships
- Entity Relationship Diagrams (ERD)
- Recompile invalid objects
- View compilation errors with smart suggestions
- **🆕 Java Usage Search** - Find where database objects are called in Java code
- Status filtering (Valid/Invalid objects)

### What's New in v1.2.0
See [CHANGELOG.md](CHANGELOG.md) for detailed information about new features:
- ✨ Java Code Search for Packages, Procedures, and Functions
- ✨ Package Bodies support with full browsing capabilities
- ✨ Manual search trigger (Enter key disabled)

## File Structure

```
DeltaMind DB/
├── search_web_app.py              # Main Flask application
├── search_db_scripts.py           # Local search functionality
├── bitbucket_search.py            # Bitbucket repository search
├── java_code_search.py            # 🆕 Java code search module
├── db_config.json                 # Database configuration
├── requirements.txt               # Python dependencies
├── templates/
│   └── search.html               # Web interface
├── CHANGELOG.md                   # 🆕 Version history and new features
├── SETUP_INSTRUCTIONS.md         # Detailed setup guide
├── start_deltamind_db.bat        # Windows launcher
└── README.md                     # This file
```

## Configuration

### Database Configuration (`db_config.json`)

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
      "name": "Default Folder",
      "path": "C:\\DeltaMind DB"
    }
  }
}
```

**Note:** Use double backslashes (`\\`) for Windows paths in JSON.

## Troubleshooting

### Cannot Connect to Database

1. Verify credentials in `db_config.json`
2. Check network connectivity to database server
3. Ensure Oracle database is running
4. Check firewall settings

### Web Interface Not Loading

1. Ensure Flask server is running
2. Check if port 5000 is available
3. Try different browser
4. Clear browser cache

### Missing Dependencies

```bash
pip install -r requirements.txt --force-reinstall
```

## Support

For detailed setup instructions, see **SETUP_INSTRUCTIONS.md**

---

**Application Version:** DeltaMind DB v1.2.0
**Last Updated:** December 17, 2024

### Recent Updates
- ✨ Java Usage Search feature
- ✨ Package Bodies support
- ✨ Manual search trigger
- See [CHANGELOG.md](CHANGELOG.md) for complete details
