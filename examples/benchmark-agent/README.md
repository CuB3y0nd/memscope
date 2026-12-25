# Benchmark Agent

This is the single example Target used by REPLAY and restored repair
experiments. It uses OpenAI Agents SDK with a local OpenAI-compatible
llama.cpp endpoint, Mem0 OSS with Qdrant, and SQLiteSession. MemScope's
Python SDK observes the existing calls and cloud tracing is disabled.

## Before you begin

Install the development tools listed in the [REPLAY prerequisites](../../benchmarks/walkthrough/README.md#start).
Place the three exact filenames from the [model profile](model-profile.json)
in `~/.local/share/llama.cpp/models/`. The launcher verifies their SHA-256
digests before use. [Extraction GGUF](https://huggingface.co/fzhnk/qwen3-4b-instruct-2507-gguf/blob/main/qwen3-4b-instruct-2507-q4_K_M.gguf) · [Embedding GGUF](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B-GGUF/blob/main/Qwen3-Embedding-0.6B-Q8_0.gguf) · [Pinned answer GGUF](https://registry.ollama.ai/v2/library/qwen3.5/blobs/sha256:02d45dc1cf451ba2475ac33b301c2dd8f985abe4c182ce04a1f2f5bf0260278d)

## Run the example

From the repository root, use the [REPLAY guide](../../benchmarks/walkthrough/README.md).
The launcher starts the needed development services and calls this
directory's [run.py](run.py). The Runner builds the same entry point into
the restored application image for comparisons. It keeps each
experiment's native stores and session state independent.

The router loads models on demand. It uses the CPU for embeddings and keeps at most two models loaded to limit device memory. It uses at most four inference threads by default to avoid CPU and swap contention on small hosts; pass `--threads 1` through `--threads 64` to tune that local resource bound. It listens at `http://127.0.0.1:8080/v1`. Keep the runtime on a trusted machine. Generation uses the embedded chat template and the pinned GGUF quantization. Embeddings use last-token pooling and a matching 1,024-dimensional Qdrant collection.

The application accepts bounded JSON Lines requests on standard input and
writes one correlated response per request to standard output. The
[protocol module](benchmark_agent/protocol.py) describes task and ingestion
inputs. Memory recall, context assembly, replies, and native writes all
happen in this application. Scenario selection and evidence grading live
outside it. See the [SDK integration](../../python/sdk/README.md) for
instrumenting your own Target.

Read the [scenario format](../../benchmarks/README.md#author-a-scenario)
to add a local workload. The [native controls](../../tests/integration/backends/mem0/README.md)
exercise isolated memory adapter behavior.
