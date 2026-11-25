# Local AI (private)

Runs an AI model **on your laptop** using [Ollama](https://ollama.com). It will be used for transaction tagging, sorting and learning. Your financial data never goes to a cloud AI.

## One-time setup (Mac)

1. **Install Ollama:** download the Mac app from https://ollama.com/download and open it once.
   (Or with Homebrew: `brew install ollama`.)
2. **Download a model:**
   ```bash
   cd ~/Desktop/project_1/tools/local-ai
   ./setup.sh
   ```
   Which model to pick:

   | Your Mac's RAM | Command | Size |
   |---|---|---|
   | 8 GB | `./setup.sh` (llama3.2:3b) | ~2 GB |
   | 16 GB or more | `./setup.sh qwen2.5:7b` | ~4.7 GB |

   Check your RAM: Apple menu → About This Mac → Memory.
3. **Test it:**
   ```bash
   python3 check_setup.py
   ```
   It tags 5 made-up transactions and shows how long each took.

## Privacy

- Ollama listens only on `127.0.0.1` (this computer). Other devices can't reach it.
- Never set `OLLAMA_HOST=0.0.0.0`. The setup script warns you if it's set.
- Internet is needed only once, to download the model. After that it works offline.
  **Proof:** turn Wi-Fi off and run `python3 check_setup.py`. It still works.
- The test uses fake transactions. Real data is used only by the app later, on this laptop.

## Speed

A 3B model takes about 1–3 seconds per transaction on a recent Mac. Slower is fine: tagging runs once per import, and learned rules skip the AI for transactions it has already seen.
