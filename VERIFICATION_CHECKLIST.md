# DeltaMind DB - Installation Verification Checklist

Use this checklist to verify your DeltaMind DB installation is complete and ready to use.

## File Structure Verification

Check that all these files exist in `C:\DeltaMind DB`:

- [ ] `search_web_app.py` - Main Flask application (78 KB)
- [ ] `search_db_scripts.py` - Search functionality (19 KB)
- [ ] `db_config.json` - Database configuration (1 KB)
- [ ] `requirements.txt` - Python dependencies (241 bytes)
- [ ] `templates/search.html` - Web interface (190 KB)
- [ ] `README.md` - Quick reference guide
- [ ] `SETUP_INSTRUCTIONS.md` - Detailed setup guide
- [ ] `start_deltamind_db.bat` - Windows launcher
- [ ] `VERIFICATION_CHECKLIST.md` - This file

## Pre-Installation Checklist

### 1. Python Installation

Check Python is installed:
```bash
python --version
```

**Expected:** Python 3.8 or higher

**If not installed:**
- Download from https://www.python.org/downloads/
- During installation, check "Add Python to PATH"
- Restart terminal after installation

### 2. Install Dependencies

Run in the `C:\DeltaMind DB` folder:
```bash
pip install -r requirements.txt
```

**Verify installation:**
```bash
pip list
```

**Expected packages:**
- Flask (3.0.0)
- oracledb (2.0.0+)
- beautifulsoup4
- requests
- colorama

## Configuration Checklist

### 1. Database Configuration

Edit `db_config.json`:

- [ ] Updated `user` with your database username
- [ ] Updated `password` with your database password
- [ ] Updated `schema` (usually same as username)
- [ ] Updated `host` (e.g., "localhost" or server address)
- [ ] Updated `port` (1521 for standard, 2484 for secure)
- [ ] Updated `service_name` (e.g., "ORCL", "hrmsdb")
- [ ] Set correct `protocol` ("tcp" or "tcps")

### 2. Search Path Configuration

- [ ] `search_paths` points to correct folder(s)
- [ ] Paths use double backslashes (`\\`) for Windows
- [ ] Folders exist and are accessible

## First Run Verification

### 1. Start the Application

**Option A - Windows Batch File:**
```bash
Double-click: start_deltamind_db.bat
```

**Option B - Manual:**
```bash
cd "C:\DeltaMind DB"
python search_web_app.py
```

### 2. Check Console Output

Look for these messages:

- [ ] ✅ "Loading Database Configuration"
- [ ] ✅ "Loaded database configuration from db_config.json"
- [ ] ✅ "Found X database environment(s)"
- [ ] ✅ "Found X search path(s)"
- [ ] ✅ "Starting web server..."
- [ ] ✅ "Running on http://0.0.0.0:5000"

**If you see errors:**
- Check SETUP_INSTRUCTIONS.md troubleshooting section
- Verify db_config.json syntax (valid JSON)
- Check file permissions

### 3. Access Web Interface

Open browser and navigate to:
```
http://localhost:5000
```

**Check:**
- [ ] Page loads successfully
- [ ] "DeltaMind DB" title is visible
- [ ] Two tabs are visible: "BitBucket Search" and "DB Search"
- [ ] No JavaScript errors in browser console (F12)

### 4. Test BitBucket Search

1. Go to "BitBucket Search" tab
2. Enter a search term (e.g., "SELECT")
3. Click "Search"

**Expected:**
- [ ] Search completes without errors
- [ ] Results are displayed with file names
- [ ] Line numbers and content are shown
- [ ] Can expand/collapse file results

### 5. Test DB Search (Database Connection)

1. Go to "DB Search" tab
2. Select database environment (e.g., "Local DB")
3. Select object type (e.g., "Tables")
4. Click "Load Tables"

**Expected:**
- [ ] Database objects load successfully
- [ ] Object count is displayed
- [ ] Can expand an object to see details
- [ ] No connection errors

**If connection fails:**
- Verify database is running
- Check credentials in db_config.json
- Test database connectivity with SQL client
- Check network/firewall settings

### 6. Test Database Object Features

Try these features:

- [ ] Expand a table to see columns
- [ ] Click "Constraints" button
- [ ] Click "Relationships" button (if table has FKs)
- [ ] Click "Triggers" button (if table has triggers)
- [ ] Click "SQL" button on a view
- [ ] Click "Dependencies" button on a package
- [ ] Search/filter objects by name

### 7. Test BitBucket Integration (if using Git)

If your search path is in a Git repository:

1. Perform a file search
2. Look for "BitBucket" button next to files

**Check:**
- [ ] BitBucket button appears
- [ ] Clicking button opens modal
- [ ] Modal shows: Project, Repository, Branch, File Path, Jira Ticket
- [ ] BitBucket URL is displayed
- [ ] "Copy URL" button works
- [ ] "Open in BitBucket" button works

## Troubleshooting Common Issues

### Issue: "Python is not recognized"

**Solution:**
1. Add Python to PATH
2. Reinstall Python with "Add to PATH" checked
3. Restart terminal/command prompt

### Issue: "pip is not recognized"

**Solution:**
1. Use `python -m pip install -r requirements.txt` instead
2. Reinstall Python ensuring pip is included

### Issue: "Module not found"

**Solution:**
```bash
pip install -r requirements.txt --force-reinstall
```

### Issue: "Address already in use"

**Solution:**
1. Port 5000 is in use by another application
2. Edit `search_web_app.py` last line:
   ```python
   app.run(debug=False, host='0.0.0.0', port=5001)
   ```
3. Access at http://localhost:5001

### Issue: "Could not connect to database"

**Solutions:**
1. Verify database is running
2. Test connection with SQL client (SQL Developer, DBeaver)
3. Check `db_config.json` credentials
4. Verify network connectivity to database server
5. Check firewall/VPN settings
6. For secure connections (tcps), verify SSL configuration

### Issue: "No module named 'oracledb'"

**Solution:**
```bash
pip install oracledb --upgrade
```

### Issue: "Templates not found"

**Solution:**
1. Verify `templates/search.html` exists
2. Ensure folder structure is correct:
   ```
   C:\DeltaMind DB\
   ├── search_web_app.py
   └── templates\
       └── search.html
   ```

## Performance Optimization

For better performance with large databases:

- [ ] Use database indexes on frequently searched columns
- [ ] Limit result sets with filters
- [ ] Use specific object type searches instead of "All"
- [ ] Close unused tabs/connections

## Security Checklist

- [ ] `db_config.json` has restricted file permissions
- [ ] Database password is strong
- [ ] Using read-only database account (recommended)
- [ ] Not exposing Flask server to public internet
- [ ] Application is only accessible within trusted network

## Backup Recommendations

Consider backing up:

- [ ] `db_config.json` (without passwords)
- [ ] Custom search paths configuration
- [ ] Any modifications to source code

## Next Steps

After verification is complete:

1. ✅ Review SETUP_INSTRUCTIONS.md for advanced configuration
2. ✅ Configure multiple database environments if needed
3. ✅ Add additional search paths for different project folders
4. ✅ Customize `db_config.json` for your organization
5. ✅ Share installation package with team members

## Support Resources

- **SETUP_INSTRUCTIONS.md** - Detailed setup and configuration guide
- **README.md** - Quick reference and feature overview
- **Flask Documentation** - https://flask.palletsprojects.com/
- **Oracle Python Driver** - https://python-oracledb.readthedocs.io/

## Verification Complete

Once all checkboxes are marked:

✅ **Your DeltaMind DB installation is complete and ready to use!**

---

**Need Help?**

1. Review SETUP_INSTRUCTIONS.md troubleshooting section
2. Check Flask server console for error messages
3. Verify database connectivity with SQL client
4. Ensure all dependencies are installed
5. Check file permissions and paths

**Version:** DeltaMind DB v1.0
**Last Updated:** December 2024
