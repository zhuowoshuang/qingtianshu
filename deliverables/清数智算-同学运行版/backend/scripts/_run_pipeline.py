"""Run real pipeline to generate scores and signals."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import logging
logging.getLogger('sqlalchemy').setLevel(logging.WARNING)

from app.db.session import SessionLocal
from app.services.real_pipeline import run_real_pipeline_sample

db = SessionLocal()
print('Running pipeline for 200 stocks...')
result = run_real_pipeline_sample(db, limit=200, trigger_source='command')
db.close()
print(f'Pipeline: {result.get("status")}, sample={result.get("sample_size")}, scores={result.get("scores_success")}, signals={result.get("signals_success")}')
