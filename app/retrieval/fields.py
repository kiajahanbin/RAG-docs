import json
import math
from django.db import models

class VectorField(models.Field):
    """pgvector storage with list-valued Python API; no driver-wide adapters."""
    def db_type(self,connection):
        return 'vector'
    def to_python(self,value):
        if value is None:return None
        return json.loads(value) if isinstance(value,str) else list(value)
    def from_db_value(self,value,expression,connection):
        return self.to_python(value)
    def get_prep_value(self,value):
        if value is None:return None
        values=self.to_python(value)
        if not 1<=len(values)<=8192 or any(type(v) not in (int,float) or not math.isfinite(v) for v in values):
            raise ValueError('Invalid finite vector')
        return json.dumps(values,allow_nan=False,separators=(',',':'))
    def get_placeholder(self,value,compiler,connection):
        return '%s::vector'
