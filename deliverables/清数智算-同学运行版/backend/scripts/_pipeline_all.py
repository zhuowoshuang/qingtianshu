"""Run full pipeline for all scored stocks."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import logging
logging.getLogger('sqlalchemy').setLevel(logging.WARNING)
logging.getLogger('app').setLevel(logging.WARNING)

from app.db.session import SessionLocal
from app.services.real_pipeline import run_real_pipeline_sample

db = SessionLocal()
print('Running pipeline for 1000 stocks (batch 1)...')
result = run_real_pipeline_sample(db, limit=1000, trigger_source='command')
db.close()
print(f'status={result.get("status")}, sample={result.get("sample_size")}, scores={result.get("scores_success")}, signals={result.get("signals_success")}')
print('DONE')
