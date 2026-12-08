"""Train an optional Qwen LoRA adapter on user-provided chat JSONL."""
import argparse

import torch
from datasets import load_dataset
from peft import LoraConfig
from trl import SFTConfig, SFTTrainer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", help="JSONL file with a messages array per example")
    parser.add_argument("--model", default="Qwen/Qwen3-1.7B")
    parser.add_argument("--output", default="adapters/teslaradar")
    args = parser.parse_args()
    dataset = load_dataset("json", data_files=args.dataset, split="train")
    trainer = SFTTrainer(
        model=args.model,
        train_dataset=dataset,
        args=SFTConfig(
            output_dir=args.output, num_train_epochs=1, per_device_train_batch_size=1,
            gradient_accumulation_steps=8, gradient_checkpointing=True, max_length=1024,
            learning_rate=2e-4, report_to="none", fp16=torch.cuda.is_available(),
        ),
        peft_config=LoraConfig(r=8, lora_alpha=16, target_modules=["q_proj", "v_proj"],
                               task_type="CAUSAL_LM"),
    )
    trainer.train()
    trainer.save_model(args.output)


if __name__ == "__main__":
    main()
