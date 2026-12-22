"""MLX worker. Only the approved snapshot arrives on stdin, never chat history during training."""

import json
from pathlib import Path
import sys
import random
import math

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.application.general import messages


def template(tokenizer, turns):
    try:
        return tokenizer.apply_chat_template(turns, tokenize=True, add_generation_prompt=True, enable_thinking=False)
    except TypeError:
        return tokenizer.apply_chat_template(turns, tokenize=True, add_generation_prompt=True)


def encode_pair(tokenizer, question, response):
    # Use the inference prefix exactly. The generic chat template inserts empty
    # reasoning tags for assistant turns, even on the non-thinking Instruct model.
    prefix = template(tokenizer, messages(question, []))
    target = tokenizer.encode(response, add_special_tokens=False)
    return prefix + target + [tokenizer.eos_token_id], len(prefix)


def answer(model, tokenizer, turns, limit):
    from mlx_lm import generate

    prompt = template(tokenizer, turns)
    if len(prompt) > 12000:
        raise ValueError("Context limit exceeded")
    return generate(
        model, tokenizer, prompt=prompt, max_tokens=limit, verbose=False
    ).strip()


def evaluate(model, tokenizer, checks, stage="check"):
    scores = []
    for index,row in enumerate(checks,1):
        print(f"ATLAS {stage} · {index} of {len(checks)}", flush=True)
        output = answer(model, tokenizer, messages(row["question"], []), 128)
        scores.append(" ".join(output.split()) == " ".join(row["answer"].split()))
    return scores


def train(base, run, rows, smoke=False, config_options=None):
    from mlx_lm import load
    import mlx.core as mx
    import mlx.nn as nn
    import mlx.optimizers as optim
    from mlx.utils import tree_flatten
    from mlx_lm.tuner.utils import linear_to_lora_layers

    print("ATLAS Loading local 4-bit Qwen…", flush=True)
    model, tokenizer = load(str(base))
    checks = [r for r in rows if r["split"] == "test"]
    examples = []
    for row in rows:
        tokens, offset = encode_pair(tokenizer, row["question"], row["answer"])
        if len(tokens) > 1024:
            print(
                "ATLAS Example exceeds 1,024 tokens. Shorten it before training.",
                flush=True,
            )
            raise ValueError("Example exceeds context limit")
        if row["split"] == "train":
            examples.append((tokens, offset))
        elif len(tokenizer.encode(row["answer"])) > 120:
            print(
                "ATLAS Example exceeds 120 reference tokens. Shorten the independent check.",
                flush=True,
            )
            raise ValueError("Use short exact reference answers")
    print("ATLAS Measuring baseline on held-out questions…", flush=True)
    before = evaluate(model, tokenizer, checks, "Baseline evaluation")
    # The final approved training example is reserved for validation, separate from the final checks.
    training, valid = examples[:-1], examples[-1]
    opts = config_options or {}
    steps = 2 if smoke else (opts.get("steps") or min(100, 2 * len(training)))
    mx.random.seed(42)
    config = dict(
        num_layers=opts.get("layers",4),
        fine_tune_type="lora",
        lora_parameters=dict(rank=opts.get("rank",8), dropout=0.0, scale=20.0),
    )
    model.freeze()
    linear_to_lora_layers(model, config["num_layers"], config["lora_parameters"])
    optimizer = optim.Adam(learning_rate=opts.get("learning_rate",1e-5))

    def loss(net, pair):
        # Single-example batches avoid padding. Predict only the response and its end token.
        tokens, offset = pair
        batch = mx.array([tokens])
        logits = net(batch[:, :-1])[:, offset - 1 :, :]
        return nn.losses.cross_entropy(logits, batch[:, offset:], reduction="mean")

    grad = nn.value_and_grad(model, loss)
    randomizer = random.Random(42)
    for step in range(steps):
        if step % len(training) == 0:
            randomizer.shuffle(training)
        value, grads = grad(model, training[step % len(training)])
        optimizer.update(model, grads)
        mx.eval(model.trainable_parameters(), optimizer.state, value)
        if not math.isfinite(value.item()):
            raise ValueError("Training loss is not finite")
        print(f"ATLAS Training LoRA · step {step+1} of {steps} · loss {value.item():.4f}", flush=True)
    validation = loss(model, valid).item()
    if not math.isfinite(validation):
        raise ValueError("Validation loss is not finite")
    (run / "adapter_config.json").write_text(json.dumps(config))
    mx.save_safetensors(
        str(run / "adapters.safetensors"),
        dict(tree_flatten(model.trainable_parameters())),
    )
    del grad, grads, optimizer
    print(
        "ATLAS Checking saved adapter against the same held-out questions…", flush=True
    )
    del model, tokenizer, training, valid
    import gc

    gc.collect()
    mx.clear_cache()
    candidate, tokenizer = load(str(base), adapter_path=str(run))
    after = evaluate(candidate, tokenizer, checks, "Candidate evaluation")
    result = dict(
        training=len(examples) - 1,
        validation=1,
        validation_loss=validation,
        iterations=steps,
        scores=[
            dict(id=row["id"], base=b, candidate=c)
            for row, b, c in zip(checks, before, after)
        ],
    )
    (run / "report.json").write_text(json.dumps(result))
    print("ATLAS Evaluation complete.", flush=True)


if __name__ == "__main__":
    mode, base, run = sys.argv[1:4]
    config = json.loads(sys.argv[4]) if len(sys.argv) > 4 else {}
    if mode == "install":
        from huggingface_hub import snapshot_download
        print("ATLAS Downloading pinned MLX model files…", flush=True)
        snapshot_download(repo_id=config["repo"], revision=config["revision"], local_dir=base,
                          allow_patterns=["*.json","*.safetensors","*.jinja","*.txt","*.model"])
        marker = Path(base)/"atlas-profile.json"
        marker.write_text(json.dumps(config))
        print("ATLAS Model download complete.", flush=True)
    else:
        data = json.load(sys.stdin)
        if mode == "chat":
            from mlx_lm import load
            model, tokenizer = load(base, adapter_path=run)
            response = answer(model, tokenizer, data, 2048)
            if response:
                print("ANSWER " + json.dumps(response))
        else:
            train(Path(base), Path(run), data, smoke=mode == "smoke", config_options=config)
