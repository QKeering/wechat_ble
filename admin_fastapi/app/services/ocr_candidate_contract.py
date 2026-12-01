"""Controlled representation normalization. Required source content is never inferred."""
from copy import deepcopy
import math
import re
from pydantic import ValidationError
from app.services import ocr_diagnostics as diag

TEXT = {'original_name','value_text','unit','reference_text','abnormal_mark','comparator','source_text','modality','findings','conclusion','institution','report_date'}
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")

def normalize(value):
    if not isinstance(value,dict): return value
    value=deepcopy(value)
    for name in ('items','imaging_text'):
        if value.get(name) is None and name in value: value[name]=[]
        rows=value.get(name)
        if not isinstance(rows,list): continue
        for row in rows:
            if not isinstance(row,dict): continue
            # These annotations are not model-calibrated; never trust generated confidence/codes.
            if name=='items':
                row['needs_review']=True
                if 'standard_code' in row: row['standard_code']=None
                if 'confidence' in row: row['confidence']=None
            page=row.get('source_page')
            if isinstance(page,str) and re.fullmatch(r'[0-9]{1,2}',page.strip()): row['source_page']=int(page)
            number=row.get('numeric_value')
            if isinstance(number,str) and NUMBER.fullmatch(number.strip()):
                parsed=float(number)
                if math.isfinite(parsed): row['numeric_value']=parsed
            for key in ('value_text',):
                v=row.get(key)
                # Preserve explicitly returned scalar numbers as text, never use numeric_value
                # to synthesize a missing value_text or source_text.
                if type(v) in (int,float) and math.isfinite(v): row[key]=str(v)
    return value

def validate_result(value, model):
    try: return model.model_validate(normalize(value))
    except ValidationError as exc:
        fields=set(model.model_fields)|TEXT|{'items','imaging_text','numeric_value','source_page','confidence','standard_code','needs_review'}
        for error in exc.errors(include_input=False,include_context=False,include_url=False)[:20]:
            path='.'.join(str(v) if type(v) is int else v if v in fields else '<extra>' for v in error['loc'])
            diag.emit('contract','validation_issue',field_path=path,error_type=error['type'])
        raise
