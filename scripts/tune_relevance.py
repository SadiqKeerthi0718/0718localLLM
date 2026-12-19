"""Fine-tune only the MiniLM scoring layer using local Python reference examples."""
from pathlib import Path
import inspect
import importlib
import torch
from src.retrieval.reranker import CrossEncoderReranker


def main():
    torch.manual_seed(19)
    torch.set_num_threads(4)
    ranker = CrossEncoderReranker(device="cpu").model
    head = ranker.model.classifier
    pairs, labels = [], []
    for module in ("math", "statistics", "itertools", "operator", "shutil", "functools"):
        lib = importlib.import_module(module)
        docs = [(n, inspect.getdoc(f)) for n, f in inspect.getmembers(lib)
                if callable(f) and not n.startswith("_") and inspect.getdoc(f)]
        for i, (name, doc) in enumerate(docs):
            for shift in (0, 1, 5):
                other, text = docs[(i + shift) % len(docs)]
                pairs.append((f"What does {module}.{name} do?", f"{module}.{other} — {text[:350]}"))
                labels.append(float(name == other))
    features = []
    handle = head.register_forward_pre_hook(lambda layer, args: features.append(args[0].detach().cpu()))
    # Preserve label order. predict() internally sorts by length before calling the head.
    ranker.model.eval()
    with torch.no_grad():
        for i in range(0, len(pairs), 16):
            queries, passages = zip(*pairs[i:i+16])
            batch = ranker.tokenizer(list(queries), list(passages), padding=True, truncation=True,
                                     max_length=512, return_tensors="pt")
            ranker.model(**batch)
    handle.remove()
    x = torch.cat(features).clone()
    y = torch.tensor(labels)
    assert len(x) == len(y)
    start = head.weight.detach().clone()
    opt = torch.optim.AdamW(head.parameters(), lr=.0002, weight_decay=0)
    for step in range(31):
        loss = torch.nn.functional.binary_cross_entropy_with_logits(head(x).flatten(), y)
        if step in (0, 30):
            print("training pairs", len(y), "step", step, "loss", loss.item())
        if step == 30:
            break
        opt.zero_grad()
        (loss + .01 * (head.weight - start).square().sum()).backward()
        opt.step()
    assert torch.isfinite(loss)
    ranker.save_pretrained(str(Path(".aeg_workspace/reference-ranker")))


if __name__ == "__main__":
    main()
