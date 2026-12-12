"""Apache mod_wsgi entry point, installed into the site's public_html."""
import os
from pathlib import Path
import site
import sys

project = Path(__file__).resolve().parents[1] / 'bizit'
venv = project / '.timeweb-venv'
dependencies = venv / 'lib' / f'python{sys.version_info.major}.{sys.version_info.minor}' / 'site-packages'
if not dependencies.is_dir():
    raise RuntimeError('Run the Bizit Timeweb installer for the Python version selected in Timeweb.')
site.addsitedir(str(dependencies))
sys.path.insert(0, str(project))
os.environ['BIZIT_PYTHON_WORKER'] = str(venv / 'bin' / 'python')

from app.timeweb import application
