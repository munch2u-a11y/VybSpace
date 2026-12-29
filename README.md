# VybSpace

**Build, run and inspect local Python agents on Linux.** Open an agent where it already lives, send a prompt and follow the calls, decisions and tool results VybSpace recorded. Sketch an upgrade on the board and connect your own coding agent over MCP to read the design, notes and source checks.

[Download the app](https://github.com/munch2u-a11y/VybSpace/archive/refs/heads/main.zip) · [Screenshots](#screenshots) · [Setup](#setup) · [Connect your coding agent](#connect-your-coding-agent-over-mcp) · [Open a Python project](#bring-your-own-agent) · [Builder guide](docs/builders.md)

[![The Palette tab with color-coded boxes and wires. Rank passages is selected and Any matches is highlighted as the BM25 drop target.](docs/palette.png)](docs/palette.png)

*The **Palette** in a Markdown Q&A draft. Select **Rank passages** and drag **BM25** onto **Any matches?** to open the wire editor. Add a note to tell your coding agent exactly what to rank.*

## Screenshots

Select an image to open it at full size.

| Running an agent | 3D architecture |
| --- | --- |
| [![Finch running a file-listing tool and returning to the model](docs/finch.png)](docs/finch.png) | [![Finch’s 3D map with visit counts on the model, tools and skill file](docs/finch-3d.png)](docs/finch-3d.png) |
| **Recorded run** | **Visual designer** |
| [![Run path paused at Next move with the call trace alongside it](docs/run-path.png)](docs/run-path.png) | [![Draft Markdown Q&A workflow with a BM25 ranking step, two branches and the component library](docs/markdown-blueprint.png)](docs/markdown-blueprint.png) |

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

3. Skip this step if you are using your own coding agent over MCP. For the tutorial, install [Ollama](https://ollama.com/download/linux) and start its local service. Finch uses `qwen3.5:9b` by default. Skip the download if you already have a tool-capable chat model you want to use.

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

### Connect your coding agent over MCP

Use a coding agent that can start a local **stdio** MCP server and edit files in your project. The connection works without Finch, Ollama or an in-app chat.

1. **Open the same project in both apps.** From the VybSpace folder, run `./vybspace "$HOME/projects/my-agent"` with your [project path](#bring-your-own-agent). Open that folder in your coding agent too.
2. **Choose the design.** Open **Palette** on the right, select a saved draft or choose **+ New blueprint**, and drag boxes and wires onto the grid. Add any special instructions in **Builder note** on the relevant box or wire. Wait for **Saved in workspace**.
3. **Connect once for this draft.** Click **Review blueprint → Connect MCP → Copy configuration**. Add the generated `vybspace` entry to your agent’s MCP settings. If it accepts JSON, merge the entry into `mcpServers` and keep your other servers. If it uses a form, choose **stdio** and enter the generated `command` and each item in `args` in order. Save and reconnect the client.
4. **Check the connection.** Send this in your coding agent’s own chat.

   > Read vyb_skill and vyb_blueprint. Tell me which workspace and design you see. Summarize the boxes, wires and my notes, then run vyb_check and explain any gaps. Don’t edit yet.

The MCP tools are read-only. When you ask for implementation, your agent uses its own editing tools. Have it run `vyb_check` again, then run a prompt in VybSpace to verify the actual path and output. A draft can have missing source matches before it is built.

The connection follows **that draft** even when VybSpace is closed. After you save changes, ask the agent to reread `vyb_blueprint`. Changing drafts leaves the agent on the original. See the [builder guide](docs/builders.md#connect-your-coding-agent) for switching, disconnecting and troubleshooting.

### Try the example or create an agent

**+ New agent** opens with **Starter** selected. Name it and choose a local Ollama chat model. Send a prompt immediately or click **System prompt**, **Notes · RAG**, **Skills**, **Tools** or **Local model** to change the agent. After a run, use **Settings** beside Send to edit it while the cards show recorded calls. Changes save directly in that agent’s workspace.

Notes start empty. Separate paragraphs with a blank line. The starter sends every paragraph with a positive TF-IDF match in score order. The skill file starts blank and no tools are enabled. The top prompt and **/plan** use only selected read tools. Editing tools are optional and apply when using this agent in Builder.

Choose **Custom** to supply your own instructions and open the full designer. **Tutorial** walks you through building a Finch-style coding assistant from a Starter, then inspecting its recorded decisions. Use a tool-capable model for the lesson. Results vary by model.

The bundled **Finch** still opens by default. Try “List the files in this workspace and explain what the coding skill helps you do.” Open **Run path**, select a decision and click **Inspect**. **Recordings** lets you replay saved events. **Run again** executes current code and can repeat real actions.

The optional second part of the tutorial covers reusable systems and blueprints. **Prepare build** fills the builder’s message for review. Use **/plan** to discuss it before making changes.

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
| `.vybspace/designs.json` inside each agent | Saved designs, notes and linked MCP blueprints shared by desktop and browser |
| `data/garage/` in the app folder | Recordings and the component library, including potentially sensitive prompts, output and source information |

Back up those folders before moving or updating the app. For a Git installation, quit the app and use `git pull --ff-only` from the same directory. Keep your own agents separate from the bundled Finch source so updates are easier. Rerun setup if you move the folder. To remove the menu entry and icon only, run `/usr/bin/python3 setup --remove`. Your files stay in place.

### Troubleshooting

- **No models listed** — Check `ollama list` and the service at `127.0.0.1:11434`. If Ollama is installed but stopped, run `ollama serve` in a separate terminal.
- **Port in use** — Try `./vybspace --port 4782` or register the menu launcher with `/usr/bin/python3 setup --port 4782`. Use only one server per installation.
- **Builder sandbox failed** — Local builders require `bwrap` and user namespaces. Check your Linux distribution's sandbox settings. The board and top prompt can be used independently.

## Project history

This repository was previously called VybPort. The [earlier social prototype](https://github.com/munch2u-a11y/VybSpace/tree/1bd6489db2a3b5f7a55b3c11801ced973a18dd9e) remains in Git history. Keep a separate copy if you need its data.

[Apache License 2.0](LICENSE)
