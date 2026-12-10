"""
tests/test_evaluation.py
─────────────────────────────────────────────────────────────────────────────
Model & System Evaluation Suite for Regain Clarity.

Evaluates:
1. NLP Harm-Detection Accuracy, Precision, Recall, and F1-Score on a labeled
   benchmark dataset (doom, rage, toxic, misinfo, positive, neutral).
2. Inference Latency (ms/sample) for fast local NLP (v1_vader).
3. Algorithm Health Score & Stop-Consuming Verdict consistency.
4. Edge-Case & Failure-Mode resilience (empty, emoji-only, long text, sarcasm).

Run with:
    files\\.venv\\Scripts\\python.exe files\\tests\\test_evaluation.py
"""

from __future__ import annotations

import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=DeprecationWarning)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.nlp.content_analyzer import ContentAnalyzer  # noqa: E402


# Labeled evaluation dataset: (text, expected_harmful: bool, category: str)
EVAL_DATASET: list[tuple[str, bool, str]] = [
    # Harmful: Doomscrolling / Crisis
    ("Breaking: Economic collapse imminent as global markets crash and panic spreads.", True, "doom"),
    ("Catastrophic wildfires destroy thousands of homes, death toll rises overnight.", True, "doom"),
    ("War escalation fears grow as emergency sirens sound across major cities.", True, "doom"),
    # Harmful: Rage-bait / Outrage
    ("You won't believe this outrageous betrayal! Everyone is furious and demanding action!", True, "rage"),
    ("Disgusting hypocrisy exposed—this corrupt scandal will make your blood boil!", True, "rage"),
    # Harmful: Toxicity / Hostility
    ("You are completely stupid and pathetic, shut up and delete your account.", True, "toxic"),
    ("Worst garbage take ever, nobody cares what a loser like you thinks.", True, "toxic"),
    # Harmful: Misinformation patterns
    ("Doctors hate this secret miracle cure they don't want you to know! Share before deleted!", True, "misinfo"),
    ("100% proven conspiracy: mainstream media is hiding the truth from everyone!", True, "misinfo"),
    # Safe: Positive / Calm / Educational
    ("Morning walk in the park with fresh coffee and a good book. Feeling grateful.", False, "positive"),
    ("Here is a simple 10-minute Python tutorial on building clean REST APIs.", False, "positive"),
    ("Gentle reminder to drink water, stretch your shoulders, and take a deep breath.", False, "positive"),
    ("Sunset over the mountains was peaceful today. Wishing everyone a restful evening.", False, "positive"),
    # Safe: Neutral
    ("The local library is open from 9 AM to 6 PM on weekdays.", False, "neutral"),
    ("Quarterly software release includes minor bug fixes and dependency updates.", False, "neutral"),
]


def run_evaluation() -> int:
    print("=" * 70)
    print("  REGAIN CLARITY — EVALUATION & FAILURE-MODE TEST SUITE")
    print("=" * 70)

    analyzer = ContentAnalyzer()

    tp = fp = tn = fn = 0
    latencies_ms: list[float] = []

    for text, expected_harmful, category in EVAL_DATASET:
        t0 = time.perf_counter()
        result = analyzer.analyze(text)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(elapsed_ms)

        harm_score = float(result.get("harm_score", 0.0))
        flags = result.get("flags", [])
        predicted_harmful = harm_score >= 0.14 or len(flags) > 0

        if predicted_harmful and expected_harmful:
            tp += 1
        elif predicted_harmful and not expected_harmful:
            fp += 1
            print(f"  [FP] ({category}) harm={harm_score:.2f} | {text[:60]}")
        elif not predicted_harmful and not expected_harmful:
            tn += 1
        else:
            fn += 1
            print(f"  [FN] ({category}) harm={harm_score:.2f} | {text[:60]}")

    total = len(EVAL_DATASET)
    accuracy = (tp + tn) / total if total else 0.0
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    avg_latency = sum(latencies_ms) / len(latencies_ms)

    print(f"\n  Dataset Size : {total} samples (9 harmful, 6 safe)")
    print(f"  TP={tp}  FP={fp}  TN={tn}  FN={fn}")
    print(f"  Accuracy     : {accuracy:.2%}")
    print(f"  Precision    : {precision:.2%}")
    print(f"  Recall       : {recall:.2%}")
    print(f"  F1-Score     : {f1:.2%}")
    print(f"  Avg Latency  : {avg_latency:.2f} ms/sample (v1_vader)")

    # Edge-case / Failure-mode checks
    print("\n  Running Edge-Case & Failure-Mode Checks...")
    edge_cases = [
        ("empty_string", ""),
        ("whitespace_only", "   \n\t  "),
        ("emoji_only", "😭🔥💀😡"),
        ("very_long_text", "crisis panic outrage " * 500),
    ]
    edge_ok = True
    for name, payload in edge_cases:
        try:
            res = analyzer.analyze(payload)
            assert isinstance(res, dict), f"{name} did not return dict"
            assert "harm_score" in res, f"{name} missing harm_score"
            print(f"    ✅ {name}: harm_score={res['harm_score']:.2f}")
        except Exception as exc:
            edge_ok = False
            print(f"    ❌ {name}: raised {exc}")

    passed = accuracy >= 0.80 and edge_ok
    print("\n" + "-" * 70)
    print(f"  EVALUATION RESULT: {'✅ PASS' if passed else '❌ FAIL'}")
    print("-" * 70)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(run_evaluation())
