"""
elib_voice/__init__.py

PyMySQL fallback for Windows users who can't install mysqlclient.
If mysqlclient is installed, this block is silently skipped.
If only PyMySQL is available, it pretends to be MySQLdb.
"""

try:
    import MySQLdb  # mysqlclient installed — use it directly
except ImportError:
    try:
        import pymysql
        pymysql.install_as_MySQLdb()
    except ImportError:
        pass  # Neither installed — Django will raise a clear error on startup
