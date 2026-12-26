"""Run the three pinned GGUF models behind one local llama.cpp endpoint."""

import argparse
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from benchmark_agent.profile import MODELS, PROFILE, verify_gguf


def main() -> int:
    """Verify artifacts, then run a foreground router with on-demand loading."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model-dir",
        type=Path,
        default=Path.home() / ".local/share/llama.cpp/models",
    )
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--models-max", type=int, default=2)
    parser.add_argument(
        "--threads", type=int, default=min(4, os.cpu_count() or 1)
    )
    args = parser.parse_args()
    if not 0 < args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if not 1 <= args.models_max <= len(MODELS):
        parser.error(f"--models-max must be between 1 and {len(MODELS)}")
    if not 1 <= args.threads <= 64:
        parser.error("--threads must be between 1 and 64")

    with TemporaryDirectory(prefix="memscope-llama-") as directory:
        workspace = Path(directory)
        sections = [
            "version = 1",
            "[*]\nparallel = 1\ncontext-shift = false\n"
            f"cache-prompt = false\ncache-ram = 0\nthreads = {args.threads}",
        ]
        try:
            for model in MODELS:
                path = args.model_dir.resolve() / model["file"]
                if "\n" in str(path) or "\r" in str(path):
                    raise ValueError(
                        "The model directory must be a single line"
                    )
                verify_gguf(path, model)
                context = model["context_tokens"]
                if model is PROFILE["embedding"]:
                    # Embed the entire original batch within one microbatch.
                    settings = (
                        "embeddings = true\npooling = last\nn-gpu-layers = 0\n"
                        f"batch-size = {context}\nubatch-size = {context}"
                    )
                else:
                    settings = "reasoning = off"
                sections.append(
                    f"[{model['name']}]\nmodel = {path}\n"
                    f"ctx-size = {context}\n{settings}"
                )
            preset = workspace / "models.ini"
            preset.write_text("\n\n".join(sections) + "\n", encoding="utf-8")
            environment = {
                key: value
                for key, value in os.environ.items()
                if not key.startswith("LLAMA_ARG_") and key != "LLAMA_API_KEY"
            }
            environment["LLAMA_CACHE"] = str(workspace / "cache")
            return subprocess.run(
                [
                    "llama-server",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(args.port),
                    "--models-preset",
                    str(preset),
                    "--models-max",
                    str(args.models_max),
                    "--no-ui",
                    "--offline",
                    "--cors-origins",
                    "localhost",
                    "--no-cors-credentials",
                ],
                env=environment,
                check=False,
            ).returncode
        except (OSError, ValueError) as error:
            parser.exit(1, f"Could not start local models: {error}\n")
        except KeyboardInterrupt:
            return 130


if __name__ == "__main__":
    raise SystemExit(main())
