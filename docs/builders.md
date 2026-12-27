# Working with builders

[Back to setup](../README.md#setup)

The **top prompt** runs the agent in the open workspace. **Builder** on the right is the coding assistant. Review its attached board text before sending. The description changes with the selected source view, recording, subsystem or draft.

## From a sketch to working code

1. Use **Test clone** for an experiment. It copies Python files, skill instructions and requirements from a project with an `app.py` entry. It reuses the interpreter. Databases, weights, environment files and other assets can require separate setup. Check absolute paths and external accounts before running the copy.
2. Open **Design** at the bottom. Add a step, decision or system. Drag a port to another card and describe how values travel along that connection. Gold dashed connections are proposals. Use **Draft options** to duplicate a design.
3. Use **Components → Build a system** to make a reusable part. Test it with sample values, then choose **Save system**. Drag it from **My components** onto a prompt or wire in another blueprint. Each insertion creates an editable copy.
4. Wait for **Saved in workspace**. Review the blueprint. When you want an implementation, ask the builder to bind the steps to actual source, then inspect **Workspace changes** and run a prompt. The diff covers indexed text files only.

The component library can also show installed integrations. An n8n workflow import reads its graph without running the workflow. A linked Habitus checkout is a source reference. Use `--habitus /path/to/checkout` to select one. Names and connections may appear in the builder brief.

## Pick a coding agent

- **Finch** uses Ollama and the bundled coding skill. Running Finch from the top prompt defaults to read-only tool use. In the Builder panel it can edit the open workspace. The Ollama group uses the same loop with another installed model. Tool calling depends on the model.
- **My agents** runs the selected Python agent from the target workspace. Resolve the builder’s own files relative to `__file__`. The environment provides `VYB_AGENT` for its own directory, `VYB_WORKSPACE` for the target, `VYB_PYTHON` for the target interpreter and `VYB_TOOLS` for the shared tool script.
- **Coding agents** detects installed Codex, Claude Code and Gemini CLIs. Configure each provider separately. For another trusted, noninteractive CLI, launch with `./vybspace --builder "My agent=my-cli --print"`. Use `{prompt}` to place the request in an argument, or omit it to read standard input.

A custom builder can use its own tools or return a single JSON object like the following one.

```json
{"vyb_tool":"read_file","args":{"path":"app.py"}}
```

VybSpace returns the tool result on the next invocation. Plain text ends the turn. Run `python3 "$VYB_TOOLS"` inside a builder session to list the shared operations.

## Name a real operation

Place a standalone comment immediately above the function, assignment or multiline condition that performs the work. The three fields give the role, display name and purpose.

```python
# vyb: formula | Reply length | Count characters after trimming the reply.
length = len(answer.strip())

# vyb: decision | Empty reply | Is the reply empty?
if length == 0:
    raise ValueError("Empty reply")
```

Roles include `engine`, `memory`, `skill`, `tool`, `model`, `worker`, `decision`, `formula`, `prompt` and `output`. Labels explain intent. The trace comes from the running process. Keep the calculation in one place and give each operation its own line.

## Access and recordings

**/plan** requests a read-only discussion. Codex uses its own planning session and sandbox. Other builders run under bubblewrap with a read-only host filesystem in planning mode. Editing makes the target writable. Builders may still read local files, inherit environment variables and reach network services. Only use trusted builders and workspaces.

**Model context** lets you opt into recording supported outgoing request bodies and detailed values for the next pulse. The request can contain private text and tool results. It cannot establish what the model server later templated or truncated. Even with detailed capture off, recordings can contain prompts, output, diagnostics, indexed source and selected metadata. Delete sensitive recordings through **Recordings** and review drafts and exports before sharing them.
