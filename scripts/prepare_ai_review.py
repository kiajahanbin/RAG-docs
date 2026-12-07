"""Create an ungraded human review packet locally, without DB or provider calls."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.retrieval.human_review import build_review


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', required=True)
    parser.add_argument('--report', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    corpus = json.loads(Path(args.dataset).read_text(encoding='utf-8'))
    report = json.loads(Path(args.report).read_text(encoding='utf-8'))
    packet = build_review(corpus, report)
    # Exclusive creation prevents accidental destruction of completed reviews.
    with Path(args.output).open('x', encoding='utf-8') as output:
        json.dump(packet, output, ensure_ascii=False, indent=2)
    print(f"Created {len(packet['cases'])} pending reviews; no quality approval recorded.")


if __name__ == '__main__':
    main()
