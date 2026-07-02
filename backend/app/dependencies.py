from .config import settings
from .db import DB


db = DB(settings.database_path)
