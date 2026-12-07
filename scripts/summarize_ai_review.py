"""Validate a completed review without sending data to an external service."""
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.retrieval.human_review import summarize_review

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--dataset', required=True)
parser.add_argument('--report', required=True)
parser.add_argument('--review', required=True)
args = parser.parse_args()
try:
    result = summarize_review(*[json.loads(Path(path).read_text(encoding='utf-8'))
                                for path in (args.dataset, args.report, args.review)])
except (ValueError, KeyError, TypeError, OSError) as exc:
    parser.exit(2, f'Invalid review: {exc}\n')
print(json.dumps(result, ensure_ascii=False, indent=2))
sys.exit(0 if result['review_complete'] and result['fail'] == 0 else 1)
