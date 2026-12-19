"""Synthetic threshold sensitivity diagnostic, independent of the retrieval fixtures."""
from src.verification.nli_verifier import NLIVerifier

PAIRS = [
    ("The east gallery is closed on Sundays.", "On Sundays the east gallery is closed.",
     "The east gallery is open every Sunday.", "The gallery sells paintings."),
    ("Every permit expires in May.", "All permits expire in May.",
     "No permits expire in May.", "Permits cost five dollars."),
    ("The lab does not admit visitors.", "Visitors cannot enter the lab.",
     "The lab welcomes visitors.", "The lab has microscopes."),
    ("Maya owns three bicycles.", "Maya has bicycles.",
     "Maya has no bicycles.", "Maya works outdoors."),
    ("The train arrived before noon.", "The train reached its destination before noon.",
     "The train arrived after noon.", "The train was full."),
    ("The library is free for students.", "Students can use the library for free.",
     "Students must pay to use the library.", "The library opens at nine."),
]


def main():
    verifier = NLIVerifier(device="cpu")
    verifier.ensure_loaded()
    pairs = [(row[0], claim, label) for row in PAIRS for label, claim in enumerate(row[1:])]
    probs = verifier._infer_pairs_batch([p for p, _, _ in pairs], [h for _, h, _ in pairs])
    for cutoff in (.55, .60, .65, .70, .75, .80, .85, .90):
        labels = [0 if p.entailment >= cutoff else 1 if p.contradiction >= cutoff else 2 for p in probs]
        print(cutoff, "correct", sum(y == pair[2] for y, pair in zip(labels, pairs)), "of", len(pairs),
              "false support", sum(y == 0 and pair[2] != 0 for y, pair in zip(labels, pairs)))


if __name__ == "__main__":
    main()
