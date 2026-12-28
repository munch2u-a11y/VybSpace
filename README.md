# VybSpace

**Build, run and inspect local Python agents on Linux.** Open an agent where it already lives, send a prompt and follow the calls, decisions and tool results VybSpace recorded. Sketch an upgrade on the board and give your coding agent a written description of the change.

[Download the app](https://github.com/munch2u-a11y/VybSpace/archive/refs/heads/main.zip) · [Screenshots](#screenshots) · [Setup](#setup) · [First run](#first-run) · [Bring your own agent](#bring-your-own-agent) · [Builder guide](docs/builders.md)

![Finch running in VybSpace. The work loop visits the local model twice and follows both outcomes of the next-move decision.](docs/finch.png)

*Finch used a file-listing tool, returned to the model and answered. The board groups repeated visits. Run path shows the individual events.*

## Screenshots

Select a screenshot to open it at full size.

| 3D architecture | Recorded run | Visual designer |
| --- | --- | --- |
| [![Finch’s 3D map with visit counts on the model, tools and skill file](docs/finch-3d.png)](docs/finch-3d.png) | [![Run path paused at Next move with the call trace alongside it](docs/run-path.png)](docs/run-path.png) | [![Draft Markdown Q&A workflow with a BM25 ranking step, two branches and the component library](docs/markdown-blueprint.png)](docs/markdown-blueprint.png) |
| Finch visited the local model twice while answering a question about its coding skill. | In the same run, **Next move** led to **Use a tool**. The trace shows the read of `SKILL.md`. | This draft ranks notes with BM25, then branches to a cited answer or a request for a relevant note. |

## Setup

VybSpace runs from its own writable folder. This release targets Linux with Python 3.11 or newer. The desktop instructions below use Ubuntu 24.04. No pip packages, Node installation or frontend build are required for VybSpace itself.

1. Extract the [ZIP](https://github.com/munch2u-a11y/VybSpace/archive/refs/heads/main.zip) into a folder you want to keep. Open a terminal there. If you prefer Git, use the following commands instead.

   ```sh
   git clone https://github.com/munch2u-a11y/VybSpace.git "$HOME/VybSpace"
   cd "$HOME/VybSpace"
   ```

2. Install the desktop libraries and the sandbox used by local builders.

   ```sh
   sudo apt update
   sudo apt install python3 python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1 bubblewrap
   ```

3. For the tutorial, install [Ollama](https://ollama.com/download/linux) and start its local service. Finch uses `qwen3.5:9b` by default. Skip the download if you already have a tool-capable chat model you want to use.

   ```sh
   ollama list
   ollama pull qwen3.5:9b
   ```

4. Register the app for your user and launch it. Run setup **without sudo**.

   ```sh
   /usr/bin/python3 setup
   ./vybspace
   ```

   You can now open **VybSpace** from Applications. To use a different model, replace the example with an exact name from `ollama list`, run `/usr/bin/python3 setup --model qwen3.5:9b-q4_K_M` and launch from Applications. For a terminal launch use `VYB_MODEL=qwen3.5:9b-q4_K_M ./vybspace`. Close any existing VybSpace window before changing launch options.

**Browser only** — Run `python3 -B garage/server.py` from the extracted folder and open [127.0.0.1:4781](http://127.0.0.1:4781). This skips the GTK installation. You can explore the board without Ollama. Running the bundled agents still needs a local model. Keep the terminal open and press Ctrl+C to stop the server.

## First run

1. **Finch** opens by default. Send “List the files in this workspace and explain what the coding skill helps you do.” The top prompt runs the current agent. Finch uses read-only tools for this example.
2. Open **Work loop**, then **Run path**. Select a decision and click **Inspect** below the board. Use **Recordings** to revisit the run. Replay steps through saved events. **Run again** executes the current code and can repeat real actions.
3. Choose **Tutorial** in the top bar. Follow the highlighted controls to create a local agent, run it, test a text-cleaning system and add it to a new blueprint.
4. **Review blueprint** shows the instructions that will accompany your message. **Prepare build** fills the message. Choose a builder on the right and review the message before clicking **Send**. Use **/plan** to discuss the change first. Run the updated agent to check what changed.

### How to read the board

| View | What it shows |
| --- | --- |
| Source map | Possible connections found by reading Python and skill files. Dynamic code can be missing. |
| Live or recorded run | Bright paths mark observations. Dim routes are possibilities. Run path lists events in recorder order, including returns and errors. Use call IDs to follow callers. Terminal output arrives separately. |
| Draft | Your proposed architecture. Built-in steps can be tested with sample data. A blueprint needs implementation before it changes the agent. |

An agent can catch an exception and still finish. **Finished after error** flags that case. **Unmapped** events have no matching source card. A trace gap means evidence is missing. Model reasoning, native-library internals, other processes and uninstrumented services are outside the trace. AI results vary by model.

## Bring your own agent

Quit any running desktop instance first. Open a trusted Python project in place. Install the project's own dependencies in its environment. In the example below, `$HOME` expands to your own home folder. Replace `projects/my-agent` with your project's location.

```sh
./vybspace "$HOME/projects/my-agent" --entry main.py
```

The default entry is `app.py` or `main.py`. VybSpace looks for `.venv/bin/python` or `venv/bin/python` in the project. Use `--python /path/to/python` to override it. A prompt normally arrives as one argument. For a named argument, append `--arg=--message --arg='{prompt}'`. Custom arguments without the placeholder send the prompt through standard input. See `./vybspace --browser --help` for the other flags.

## Local data and safety

Use VybSpace on a trusted, single-user machine. Keep the server on loopback. A pulse runs real code with your permissions. Tools may change files or use external services. A builder may send project content to its configured provider. Review the [builder and privacy notes](docs/builders.md) before connecting a project.

| Location | Contents |
| --- | --- |
| `agents/` in the app folder | Agents created here and test clones |
| `.vybspace/designs.json` inside each agent | Saved designs shared by desktop and browser |
| `data/garage/` in the app folder | Recordings and the component library, including potentially sensitive prompts, output and source information |

Back up those folders before moving or updating the app. For a Git installation, quit the app and use `git pull --ff-only` from the same directory. Keep your own agents separate from the bundled Finch source so updates are easier. Rerun setup if you move the folder. To remove the menu entry and icon only, run `/usr/bin/python3 setup --remove`. Your files stay in place.

### Troubleshooting

- **No models listed** — Check `ollama list` and the service at `127.0.0.1:11434`. If Ollama is installed but stopped, run `ollama serve` in a separate terminal.
- **Port in use** — Try `./vybspace --port 4782` or register the menu launcher with `/usr/bin/python3 setup --port 4782`. Use only one server per installation.
- **Builder sandbox failed** — Local builders require `bwrap` and user namespaces. Check your Linux distribution's sandbox settings. The board and top prompt can be used independently.

## Project history

This repository was previously called VybPort. The [earlier social prototype](https://github.com/munch2u-a11y/VybSpace/tree/1bd6489db2a3b5f7a55b3c11801ced973a18dd9e) remains in Git history. Keep a separate copy if you need its data.

[Apache License 2.0](LICENSE)
