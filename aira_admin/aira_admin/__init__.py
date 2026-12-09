# PyMySQL stands in for mysqlclient (pure Python, no compiler needed on Windows)
try:
    import pymysql

    pymysql.install_as_MySQLdb()
except ImportError:  # only needed when AIRA_DB_ENGINE=mysql
    pass

# Celery is optional (not used by the web app itself)
try:
    from .celery import app as celery_app

    __all__ = ("celery_app",)
except ImportError:
    __all__ = ()
