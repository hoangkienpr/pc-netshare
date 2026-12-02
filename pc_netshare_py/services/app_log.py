import logging, os, sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
try:
    from .system import CONFIG_DIR
except Exception:
    CONFIG_DIR = Path.home() / '.pcnetshare'

LOG_FILE = CONFIG_DIR / 'app.log'

def get_logger(name='pcnetshare'):
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.DEBUG)
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        fh = RotatingFileHandler(LOG_FILE, maxBytes=2_000_000, backupCount=3, encoding='utf-8')
        fh.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(name)s: %(message)s'))
        logger.addHandler(fh)
    except Exception:
        pass
    sh = logging.StreamHandler(sys.stderr)
    sh.setLevel(logging.INFO)
    sh.setFormatter(logging.Formatter('%(levelname)s: %(message)s'))
    logger.addHandler(sh)
    return logger

log = get_logger()
