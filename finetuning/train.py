"""Offline smoke checks and reproducible fine-tuning entry points."""
import argparse
import json
from pathlib import Path

LABELS = "product inventory order analytics knowledge chat unknown".split()


def read(path, task):
    rows = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        row = json.loads(line)
        fields = ("text", "label") if task == "bert" else ("instruction", "answer")
        if not all(isinstance(row.get(k), str) and row[k].strip() for k in fields):
            raise ValueError(f"{path}:{n}: require {fields}")
        if task == "bert" and row["label"] not in LABELS:
            raise ValueError(f"{path}:{n}: unknown label")
        rows.append(row)
    if not rows:
        raise ValueError("empty dataset")
    return rows


def encode(row, tok, limit):
    if "instruction" not in row:
        return dict(tok(row["text"], truncation=True, max_length=limit),
                    labels=LABELS.index(row["label"]))
    messages = [{"role": "user", "content": row["instruction"]}]
    prefix = tok.apply_chat_template(messages, tokenize=True, add_generation_prompt=True,
                                     enable_thinking=False)
    answer = tok.encode(row["answer"], add_special_tokens=False) + [tok.eos_token_id]
    ids = prefix + answer
    if len(ids) > limit:
        raise ValueError("SFT example exceeds --length, split it or raise the limit")
    return dict(input_ids=ids, attention_mask=[1] * len(ids),
                labels=[-100] * len(prefix) + answer)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("task", choices=["bert", "qwen"])
    p.add_argument("data")
    p.add_argument("--valid")
    p.add_argument("--model")
    p.add_argument("--out")
    p.add_argument("--length", type=int)
    p.add_argument("--epochs", type=float, default=3)
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    rows = read(args.data, args.task)
    valid = read(args.valid, args.task) if args.valid else []
    bert = args.task == "bert"
    field = "text" if bert else "instruction"
    if {r[field].strip() for r in rows} & {r[field].strip() for r in valid}:
        raise ValueError("train/validation overlap")
    if args.check:
        print(args.task, "valid rows:", len(rows), "validation:", len(valid))
        return
    if not args.out or (Path(args.out).exists() and any(Path(args.out).iterdir())):
        p.error("choose a new --out directory")
    import torch
    from transformers import (AutoTokenizer, AutoModelForSequenceClassification,
        AutoModelForCausalLM, Trainer, TrainingArguments, DataCollatorWithPadding,
        DataCollatorForSeq2Seq, set_seed)
    set_seed(42)
    base = args.model or ("google-bert/bert-base-chinese" if bert else "Qwen/Qwen3-8B")
    limit = args.length or (128 if bert else 2048)
    tok = AutoTokenizer.from_pretrained(base)
    train = [encode(r, tok, limit) for r in rows]
    dev = [encode(r, tok, limit) for r in valid]
    bf16 = torch.cuda.is_available() and torch.cuda.is_bf16_supported()
    if bert:
        model = AutoModelForSequenceClassification.from_pretrained(
            base, num_labels=len(LABELS), id2label=dict(enumerate(LABELS)),
            label2id={v: i for i, v in enumerate(LABELS)})
        collator = DataCollatorWithPadding(tok)
    else:
        from peft import LoraConfig, get_peft_model
        model = AutoModelForCausalLM.from_pretrained(
            base, torch_dtype=torch.bfloat16 if bf16 else torch.float32)
        model.config.use_cache = False
        model = get_peft_model(model, LoraConfig(task_type="CAUSAL_LM", r=16,
            lora_alpha=32, lora_dropout=0.05,
            target_modules=["q_proj", "k_proj", "v_proj", "o_proj"]))
        collator = DataCollatorForSeq2Seq(tok, label_pad_token_id=-100)
    config = TrainingArguments(
        output_dir=args.out, num_train_epochs=args.epochs,
        learning_rate=2e-5 if bert else 1e-4,
        per_device_train_batch_size=16 if bert else 1,
        per_device_eval_batch_size=8 if bert else 1,
        gradient_accumulation_steps=1 if bert else 8,
        gradient_checkpointing=not bert,
        gradient_checkpointing_kwargs={"use_reentrant": False},
        bf16=bf16, logging_steps=1, save_strategy="no", report_to="none",
        eval_strategy="epoch" if dev else "no", prediction_loss_only=not bert)
    def accuracy(pred):
        return {"accuracy": float((pred.predictions.argmax(-1) == pred.label_ids).mean())}
    trainer = Trainer(model=model, args=config, train_dataset=train,
        eval_dataset=dev or None, data_collator=collator,
        compute_metrics=accuracy if bert else None)
    trainer.train()
    trainer.save_model(args.out)
    tok.save_pretrained(args.out)


if __name__ == "__main__":
    main()
